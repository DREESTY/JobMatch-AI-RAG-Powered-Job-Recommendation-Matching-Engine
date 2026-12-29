import pytest

from app.rag.retriever import JobRetriever
from app.schemas.jobs import JobCreate
from app.services import job_service
from tests.builders import JOBS_CSV, job_payload
from tests.conftest import ingest_csv


def titles(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [(item.get("job") or item)["title"] for item in response.json()["items"]]


def search(client, query, **options):
    return client.post("/api/jobs/search", json={"query": query, **options})


def test_ingested_jobs_are_stored_and_indexed(client, retriever):
    response = ingest_csv(client)
    assert response.json() == {"created": 5, "duplicates": 0, "errors": [], "indexed_jobs": 5}
    assert len(retriever.vectors.job_hashes) == 5
    assert retriever.vectors.passage_count >= 10
    assert client.get("/api/health").json()["indexed_jobs"] == 5


def test_own_jobs_pass_the_india_filters(client):
    ingest_csv(client)
    client.post("/api/jobs", json=job_payload(title="Tester", location="Pune, India"))
    in_pune = client.get("/api/jobs", params={"market": "in_india", "city": "Pune"}).json()["items"]
    tester = next(job for job in in_pune if job["title"] == "Tester")
    assert tester["india_eligible"] is True and tester["city_names"] == ["Pune"]
    assert "Tester" in titles(search(client, "tester", filters={"market": "india"}))


def test_reimporting_skips_duplicates(client):
    ingest_csv(client)
    assert ingest_csv(client).json()["duplicates"] == 5
    assert client.get("/api/jobs").json()["total"] == 5


def test_import_errors(client):
    broken = JOBS_CSV + "Dev,,Pune,Missing company but long enough text,,,,,,,\n"
    body = ingest_csv(client, broken).json()
    assert body["created"] == 5
    assert "company" in body["errors"][0]["message"]
    assert ingest_csv(client, "").status_code == 422
    files = {"file": ("jobs.xlsx", b"x", "application/octet-stream")}
    assert client.post("/api/jobs/ingest", files=files).status_code == 415
    assert client.post("/api/jobs/ingest").status_code == 422


def test_index_repairs_itself_after_losing_its_files(client, retriever, settings, db):
    ingest_csv(client)
    for file in settings.index_dir.iterdir():
        file.unlink()
    fresh = JobRetriever(settings, retriever.embeddings)
    assert fresh.vectors.passage_count == 0
    assert fresh.sync(db) == 5
    assert fresh.vectors.passage_count == retriever.vectors.passage_count


def test_unchanged_jobs_are_not_embedded_again(client, retriever, settings, db, monkeypatch):
    ingest_csv(client)
    restarted = JobRetriever(settings, retriever.embeddings)
    monkeypatch.setattr(
        type(retriever.embeddings), "embed", lambda *_: pytest.fail("should not embed")
    )
    assert restarted.sync(db) == 5


def test_manual_job_and_delete(client, retriever):
    response = client.post("/api/jobs", json=job_payload())
    assert response.status_code == 201
    job = response.json()
    assert job["required_skills"] == ["Data Visualization", "SQL"]
    assert job["is_owner"]
    assert client.post("/api/jobs", json=job_payload()).status_code == 409
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 204
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert retriever.vectors.passage_count == 0


@pytest.mark.parametrize(
    "change",
    [
        {"title": " "},
        {"description": "short"},
        {"min_years": 5, "max_years": 2},
        {"employment_type": "gig"},
        {"source_url": "javascript:alert(1)"},
    ],
)
def test_invalid_manual_jobs(client, change):
    assert client.post("/api/jobs", json=job_payload(**change)).status_code == 422


def test_imported_jobs_are_private(client, new_client, db, retriever):
    ingest_csv(client)
    job_id = client.get("/api/jobs").json()["items"][0]["id"]
    other = new_client("other@example.com", "Other")
    assert other.get("/api/jobs").json()["total"] == 0
    assert other.get(f"/api/jobs/{job_id}").status_code == 404
    assert other.delete(f"/api/jobs/{job_id}").status_code == 404
    assert search(other, "data analyst").json()["total"] == 0
    assert not any(other.get("/api/jobs/facets").json().values())


def test_shared_jobs_are_visible_to_all_but_not_deletable(client, db, retriever):
    record = JobCreate(**job_payload())
    job_service.ingest(db, retriever, [record], source="CSV import", owner_id=None)
    [job] = client.get("/api/jobs").json()["items"]
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 403


def test_list_filters_sorting_and_pagination(client):
    ingest_csv(client)

    def listed(**params):
        return titles(client.get("/api/jobs", params=params))

    assert listed(title="analyst", sort="title") == ["Data Analyst", "Data Analyst Intern"]
    assert listed(company="gamma") == ["Machine Learning Engineer"]
    assert listed(location="berlin") == ["Senior iOS Developer"]
    assert listed(experience_level="intern") == ["Data Analyst Intern"]
    assert listed(employment_type="contract") == ["DevOps Engineer"]
    assert listed(remote_only=True) == ["Machine Learning Engineer"]
    assert listed(title="%") == []  # wildcards are escaped
    first = listed(sort="title", page=1, page_size=2)
    third = listed(sort="title", page=3, page_size=2)
    assert (len(first), len(third)) == (2, 1)
    assert client.get("/api/jobs", params={"page_size": 1000}).status_code == 422
    assert client.get("/api/jobs", params={"page": 0}).status_code == 422


def test_search_understands_and_applies_the_query(client):
    ingest_csv(client)
    response = search(client, "Find data analyst internships requiring SQL and Python")
    assert titles(response) == ["Data Analyst Intern"]
    body = response.json()
    assert body["interpretation"]["employment_type"] == "internship"
    assert body["items"][0]["matched_query_skills"] == ["SQL", "Python"]
    assert body["items"][0]["match_score"] is None  # no profile yet

    assert titles(search(client, "churn prediction with PyTorch"))[0] == "Machine Learning Engineer"
    assert titles(search(client, "kubernetes jobs in London"))[0] == "DevOps Engineer"


def test_search_relaxes_inferred_but_not_explicit_filters(client):
    ingest_csv(client)
    relaxed = search(client, "part-time iOS developer").json()
    assert "ignored" in relaxed["interpretation"]["relaxation"]
    assert relaxed["items"][0]["job"]["title"] == "Senior iOS Developer"
    strict = search(client, "iOS developer", filters={"employment_type": "part_time"}).json()
    assert strict["total"] == 0


def test_search_sorting_pagination_and_nonsense(client):
    ingest_csv(client)
    everything = titles(search(client, "data machine mobile builds", sort="title"))
    assert everything == sorted(everything, key=str.lower)
    paged = search(client, "data machine mobile builds", sort="title", page=2, page_size=1).json()
    assert paged["items"][0]["job"]["title"] == everything[1]
    assert paged["total"] == len(everything)
    assert search(client, "qwxyz zzkqj").json()["total"] == 0
    assert search(client, "").status_code == 422


def test_search_includes_match_scores_for_candidates(ready_client):
    hit = search(ready_client, "data analyst").json()["items"][0]
    detail = ready_client.get(f"/api/recommendations/{hit['job']['id']}").json()
    assert hit["match_score"] == detail["match"]["score"]


def test_empty_catalogue(client):
    assert client.get("/api/jobs").json()["total"] == 0
    assert search(client, "python").json()["total"] == 0


def test_search_prefers_the_right_occupation_to_the_right_place(client):
    support = "Answer questions of our customers by phone and email and document every case."
    backend = "Develop REST services with Python and PostgreSQL and write tests for them."
    for title, location, description in (
        ("Junior Support Engineer", "Pune, India", support),
        ("Junior Backend Engineer", "Chennai, India", backend),
    ):
        payload = job_payload(title=title, location=location, description=description)
        assert client.post("/api/jobs", json=payload | {"experience_level": "junior"}).is_success
    result = search(client, "Junior backend developer in Pune").json()
    assert result["items"][0]["job"]["title"] == "Junior Backend Engineer"
    assert "No close match in Pune" in result["interpretation"]["relaxation"]
    # A role that nobody offers still leaves the jobs that meet the conditions.
    other = search(client, "Junior astronaut in Pune").json()
    assert other["interpretation"]["relaxation"] is None
