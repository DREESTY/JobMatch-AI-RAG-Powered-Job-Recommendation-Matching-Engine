"""The search index inside PostgreSQL must give the same results as the one in memory."""

import os

import numpy as np
import pytest
from sqlalchemy import func, text

from app.models import Job
from app.rag.database_index import DatabaseRetriever
from app.rag.embeddings import build_embedding_service
from app.rag.retriever import get_retriever
from tests.builders import make_pdf
from tests.conftest import ingest_csv, upload_resume

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="needs PostgreSQL with pgvector"
)


@pytest.fixture
def stored(settings, session_factory) -> DatabaseRetriever:
    return DatabaseRetriever(settings, build_embedding_service(settings), session_factory)


def test_same_results_as_the_index_in_memory(client, db, retriever, stored):
    ingest_csv(client)
    assert stored.sync_all(db) == retriever.sync_all(db) == 5
    ids = [row.id for row in db.query(Job.id)]
    queries = retriever.embeddings.embed(["python developer with sql", "machine learning"])
    for words, allowed in (
        ("python sql developer", ids),
        ("machine learning python python", ids[1:4]),
        ("c++ the unknownword", ids),
    ):
        expected = retriever.retrieve(queries, words, allowed)
        actual = stored.retrieve(queries, words, allowed)
        for name in ("semantic", "keyword"):
            one, two = dict(getattr(expected, name)), dict(getattr(actual, name))
            assert one.keys() == two.keys()
            assert [one[i] for i in one] == pytest.approx([two[i] for i in one], abs=1e-3)
        assert [i for i, _ in actual.keyword] == [i for i, _ in expected.keyword]
    in_memory, in_database = retriever.job_vectors(ids), stored.job_vectors(ids)
    assert in_memory.keys() == in_database.keys()
    assert all(np.allclose(in_memory[i], in_database[i], atol=1e-3) for i in ids)
    assert stored.retrieve(queries, "python", []).fused == []


def test_changed_and_deleted_jobs(client, db, stored, monkeypatch):
    ingest_csv(client)
    stored.sync_all(db)
    monkeypatch.setattr(type(stored.embeddings), "embed", lambda *_: pytest.fail("known already"))
    assert stored.sync_all(db) == 5
    monkeypatch.undo()

    job = db.query(Job).first()
    hashes = {j.id: j.content_hash for j in db.query(Job)}
    job.content_hash = "changed"
    db.commit()
    assert job.id not in stored.indexed(hashes)
    stored.sync(db, wait=False)
    assert stored.indexed(hashes) == hashes
    db.delete(job)
    db.commit()
    assert stored.size()[0] == 4
    left = "SELECT count(*) FROM job_passage_vectors WHERE job_id = :id"
    assert db.scalar(text(left), {"id": job.id}) == 0
    stored.reset()
    assert stored.size()[0] == 0


def test_a_web_server_leaves_large_imports_to_the_worker(client, db, stored, monkeypatch):
    ingest_csv(client)
    monkeypatch.setattr("app.rag.database_index._LEAVE_TO_WORKER", 4)
    assert stored.sync(db) == 5  # own imports are always indexed
    db.query(Job).update({"owner_id": None, "content_hash": func.concat("new", Job.id)})
    db.commit()
    hashes = {j.id: j.content_hash for j in db.query(Job)}
    stored.sync_in_background(db)
    assert stored.indexed(hashes) == {}
    wanted = min(hashes)
    stored.sync(db, job_id=wanted)  # except for the job that somebody looks at
    assert list(stored.indexed(hashes)) == [wanted]


def test_whole_journey(app, client, stored):
    app.dependency_overrides[get_retriever] = lambda: stored
    assert upload_resume(client, make_pdf()).status_code == 200
    assert ingest_csv(client).json()["created"] == 5
    assert client.post("/api/recommendations/generate").json()["generated"] == 5
    found = client.post(
        "/api/jobs/search", json={"query": "python", "filters": {"market": ""}}
    ).json()
    assert found["items"] and found["items"][0]["match_score"] is not None
    job_id = client.get("/api/recommendations").json()["items"][0]["job"]["id"]
    assert client.get(f"/api/recommendations/{job_id}").json()["evidence"]
    assert client.delete(f"/api/jobs/{job_id}").status_code == 204
    assert client.get("/api/health").json()["indexed_jobs"] == 4


def test_a_server_can_start_while_the_worker_is_indexing(client, db, settings, stored, monkeypatch):
    ingest_csv(client)
    embed = type(stored.embeddings).embed

    def start_another_server(service, texts):
        db.execute(text("SELECT 1"))
        with stored._sessions() as other:
            other.execute(text("SET lock_timeout = '2s'"))
            other.execute(text("ALTER TABLE jobs ENABLE ROW LEVEL SECURITY"))
            other.rollback()
        DatabaseRetriever(settings, stored.embeddings, stored._sessions)
        return embed(service, texts)

    monkeypatch.setattr(type(stored.embeddings), "embed", start_another_server)
    assert stored.sync_all(db) == 5
