from sqlalchemy import select

from app.models import CandidateChunk
from app.rag.retriever import JobRetriever
from tests.builders import make_docx
from tests.conftest import upload_resume


def editable(profile: dict) -> dict:
    drop = {
        "name", "email", "skills_by_category", "resume_filename", "resume_uploaded_at",
        "updated_at", "is_matchable", "experience_summary", "extraction_confidence",
    }  # fmt: skip
    return {key: value for key, value in profile.items() if key not in drop}


def test_upload_creates_a_structured_profile_with_embeddings(client, db, settings):
    response = upload_resume(client)
    assert response.status_code == 200
    body = response.json()
    assert "experience" in body["detected_sections"]
    profile = client.get("/api/resume/profile").json()
    assert profile == body["profile"]
    assert profile["resume_filename"] == "resume.pdf"
    assert profile["is_matchable"]
    assert "SQL" in profile["skills_by_category"]["Programming"]
    assert len(profile["experience"]) == 2

    chunks = db.scalars(select(CandidateChunk)).all()
    assert {"summary", "skills", "experience", "projects", "education"} <= {
        c.section for c in chunks
    }
    assert all(len(c.embedding) == 512 * 4 for c in chunks)
    assert len(list(settings.upload_dir.rglob("*.pdf"))) == 1


def test_docx_upload_replaces_the_previous_file(client, settings):
    upload_resume(client)
    assert upload_resume(client, make_docx(), "new.docx").status_code == 200
    files = [p.suffix for p in settings.upload_dir.rglob("*") if p.is_file()]
    assert files == [".docx"]


def test_path_components_in_the_filename_are_ignored(client, settings):
    response = upload_resume(client, name="..\\..\\evil.pdf")
    assert response.json()["profile"]["resume_filename"] == "evil.pdf"
    [stored] = [p for p in settings.upload_dir.rglob("*") if p.is_file()]
    assert stored.name != "evil.pdf"


def test_invalid_uploads(client, settings):
    assert upload_resume(client, b"text", "resume.txt").status_code == 415
    assert upload_resume(client, b"").status_code == 422
    assert upload_resume(client, b"broken").status_code == 422
    assert upload_resume(client, b"%PDF-" + b"0" * (1024 * 1024 + 1)).status_code == 413
    assert client.post("/api/resume/upload").status_code == 422
    assert not client.get("/api/resume/profile").json()["is_matchable"]
    assert not settings.upload_dir.exists()


def test_failed_upload_keeps_the_existing_profile(client):
    before = upload_resume(client).json()["profile"]
    upload_resume(client, b"broken")
    assert client.get("/api/resume/profile").json() == before


def test_extracted_data_can_be_corrected(client, db):
    data = editable(upload_resume(client).json()["profile"])
    data["skills"] = ["golang", "Go", "Kafka"]
    data["years_experience"] = 7
    data["preferred_locations"] = ["Pune"]
    response = client.put("/api/resume/profile", json=data)
    assert response.status_code == 200
    profile = client.get("/api/resume/profile").json()
    assert profile["skills"] == ["Go", "Apache Kafka"]
    assert profile["years_experience"] == 7
    texts = db.scalars(select(CandidateChunk.text).where(CandidateChunk.section == "skills"))
    assert list(texts) == ["Skills: Go, Apache Kafka"]


def test_new_upload_keeps_job_preferences(client):
    data = editable(client.get("/api/resume/profile").json())
    data["preferred_roles"] = ["Data Analyst"]
    client.put("/api/resume/profile", json=data)
    assert upload_resume(client).json()["profile"]["preferred_roles"] == ["Data Analyst"]


def test_invalid_profile_values_are_rejected(client):
    data = editable(client.get("/api/resume/profile").json())
    for change in ({"years_experience": -1}, {"experience_level": "wizard"}, {"unknown": 1}):
        assert client.put("/api/resume/profile", json={**data, **change}).status_code == 422


def test_resume_file_can_be_deleted_separately(client, settings):
    upload_resume(client)
    response = client.delete("/api/resume/file")
    assert response.json()["resume_filename"] is None
    assert response.json()["skills"]
    assert not any(p.is_file() for p in settings.upload_dir.rglob("*"))
    assert client.delete("/api/resume/file").status_code == 404


def test_profile_is_embedded_again_when_the_model_changes(ready_client, retriever, app, db):
    from app.rag.embeddings import EmbeddingService, HashingEmbeddings
    from app.rag.retriever import get_retriever

    other = EmbeddingService(HashingEmbeddings(64), "hashing-64", (0.0, 0.5))
    replacement = JobRetriever(retriever._settings, other)
    app.dependency_overrides[get_retriever] = lambda: replacement
    assert ready_client.get("/api/recommendations").json()["is_stale"]
    assert ready_client.post("/api/recommendations/generate").status_code == 200
    assert {c.embedding_model for c in db.scalars(select(CandidateChunk))} == {"hashing-64"}
