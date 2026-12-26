"""From a provider listing to search, recommendations, analysis and administration."""

import httpx
import pytest
from sqlalchemy import select

from app.api.routes import admin as admin_route
from app.jobs.ingestion import synchronise
from app.jobs.providers import all_providers
from app.jobs.scheduler import run_selected
from app.models import ProviderState, User, utcnow
from app.services import catalogue_service, job_service
from tests.conftest import upload_resume
from tests.provider_payloads import (
    LONG_TEXT,
    arbeitnow_job,
    himalayas_job,
    offline,
    remotive_job,
)

ANALYST = "Build Tableau dashboards, clean survey data and write SQL queries for our store teams."


def respond(request: httpx.Request) -> httpx.Response:
    if request.url.host == "himalayas.app":
        jobs = [
            himalayas_job(
                "retail/jobs/data-analyst-intern", title="Data Analyst Intern",
                companyName="Retail Corp", employmentType="Intern",
                description=f"<p>{ANALYST}</p>",
            ),
            himalayas_job(minSalary=1200000, maxSalary=1800000, currency="INR"),
        ]  # fmt: skip
        return httpx.Response(200, json={"jobs": jobs})
    if request.url.host == "remotive.com":
        return httpx.Response(200, json={"jobs": [remotive_job()]})
    first = request.url.host == "www.arbeitnow.com"
    jobs = [arbeitnow_job(), arbeitnow_job("ml", title="AI Engineer", location="Paris")]
    body = {"data": jobs if first else [], "links": {"next": None}}
    return httpx.Response(200, json=body)


@pytest.fixture
def catalogue(session_factory, settings, db, retriever):
    """Five real jobs from three providers, next to the demo jobs."""
    job_service.seed_demo_jobs(db, retriever)
    for key in ("himalayas", "arbeitnow", "remotive"):
        provider = all_providers(settings)[key]
        run = synchronise(session_factory, settings, provider, "manual", None, offline(respond))
        assert run.status == "success"
    retriever.sync(db)


@pytest.fixture
def admin(client, db):
    db.scalars(select(User)).one().is_admin = True
    db.commit()
    return client


def listed(client, **params):
    response = client.get("/api/jobs", params=params)
    assert response.status_code == 200, response.text
    return [job["title"] for job in response.json()["items"]]


def find(client, query, **filters):
    response = client.post("/api/jobs/search", json={"query": query, "filters": filters})
    assert response.status_code == 200, response.text
    return response.json()


def test_visitors_can_browse_without_an_account(anonymous, catalogue):
    page = anonymous.get("/api/jobs").json()
    assert page["total"] == 5
    assert not any(job["is_demo"] for job in page["items"])
    job = anonymous.get(f"/api/jobs/{page['items'][0]['id']}").json()
    assert job["original_application_url"].startswith("https://")
    assert job["sources"][0]["source_name"] == job["source_name"]
    assert find(anonymous, "python developer")["total"] > 0
    assert anonymous.get("/api/jobs/facets").json()["sources"] == [
        "Arbeitnow", "Himalayas", "Remotive",
    ]  # fmt: skip


def test_filters(anonymous, catalogue):
    indian = {"Data Analyst Intern", "SDET - Automation"}
    assert set(listed(anonymous, source="Himalayas")) == indian
    assert set(listed(anonymous, country="India")) == indian
    assert set(listed(anonymous, location="Europe")) == {"Python Developer", "AI Engineer"}
    assert listed(anonymous, location="Munich") == []
    assert len(listed(anonymous, remote_only=True)) == 3
    assert listed(anonymous, employment_type="internship") == ["Data Analyst Intern"]
    assert len(listed(anonymous, posted_within_days=365)) == 5
    assert anonymous.get("/api/jobs", params={"posted_within_days": 0}).status_code == 422
    dates = [
        job["source_published_at"] for job in anonymous.get("/api/jobs").json()["items"]
    ]  # newest first
    assert dates == sorted(dates, reverse=True)


def test_place_aware_search(anonymous, catalogue):
    intern = find(anonymous, "Data Analyst Intern in India")
    assert intern["items"][0]["job"]["title"] == "Data Analyst Intern"
    assert intern["interpretation"]["relaxation"] is None
    city = find(anonymous, "Data Analyst Intern in Bangalore")
    assert "India" in city["interpretation"]["relaxation"]
    assert city["items"][0]["job"]["title"] == "Data Analyst Intern"
    europe = find(anonymous, "AI Engineer in Europe")
    assert europe["items"][0]["job"]["title"] == "AI Engineer"
    assert {hit["job"]["source_name"] for hit in europe["items"]} == {"Arbeitnow"}


def test_from_listing_to_recommendation_analysis_and_application(client, catalogue):
    upload_resume(client)
    result = client.post("/api/recommendations/generate").json()
    assert result["jobs_considered"] == 5
    items = client.get("/api/recommendations").json()["items"]
    assert not any(item["job"]["is_demo"] for item in items)
    assert len({item["job"]["id"] for item in items}) == len(items)
    best = items[0]["job"]
    assert best["title"] == "Data Analyst Intern"
    assert best["source_name"] == "Himalayas"
    assert best["original_application_url"] == (
        "https://himalayas.app/companies/retail/jobs/data-analyst-intern?utm_source=api"
    )
    analysis = client.get(f"/api/recommendations/{best['id']}").json()
    assert analysis["explanation"]["generated_by"] == "rules"
    assert {s["skill"] for s in analysis["match"]["skills"] if s["status"] == "matched"} >= {"SQL"}
    for evidence in analysis["evidence"]:
        assert evidence["job_text"].split(": ", 1)[-1] in analysis["job"]["description"] or (
            evidence["job_text"].startswith("Data Analyst Intern.")
        )


def test_demo_recommendations_are_a_separate_set(client, catalogue):
    upload_resume(client)
    client.post("/api/recommendations/generate")
    client.post("/api/recommendations/generate", params={"demo": True})
    real = client.get("/api/recommendations").json()
    demo = client.get("/api/recommendations", params={"demo": True}).json()
    assert (real["total"], real["is_stale"], demo["is_stale"]) == (5, False, False)
    assert demo["total"] > 5
    assert all(item["job"]["is_demo"] for item in demo["items"])
    dashboard = client.get("/api/analysis/dashboard").json()
    assert dashboard["recommended_jobs"] == 5
    assert dashboard["catalogue"]["active_jobs"] == 5
    assert dashboard["catalogue"]["demo_jobs"] >= 100
    gaps = client.get("/api/analysis/skill-gaps", params={"demo": True}).json()
    assert gaps["jobs_analysed"] == demo["total"]


def test_closed_jobs_leave_recommendations_but_explain_themselves(
    client, catalogue, session_factory, settings, db
):
    upload_resume(client)
    client.post("/api/recommendations/generate")
    job = client.get("/api/jobs", params={"source": "Remotive"}).json()["items"][0]

    def without_it(_):
        return httpx.Response(200, json={"jobs": [remotive_job(2, title="Data Scientist")]})

    provider = all_providers(settings)["remotive"]
    synchronise(session_factory, settings, provider, "manual", None, offline(without_it))
    ids = [i["job"]["id"] for i in client.get("/api/recommendations").json()["items"]]
    assert job["id"] not in ids
    detail = client.get(f"/api/jobs/{job['id']}").json()
    assert (detail["is_active"], detail["inactive_reason"]) == (False, "closed")
    assert client.get("/api/recommendations").json()["is_stale"]


def test_only_changed_jobs_are_embedded_again(
    catalogue, session_factory, settings, db, retriever, monkeypatch
):
    embedded = []
    original = retriever._embed_jobs
    monkeypatch.setattr(
        retriever, "_embed_jobs", lambda jobs: (embedded.extend(jobs), original(jobs))
    )

    def changed(_):
        return httpx.Response(200, json={"jobs": [remotive_job(description=LONG_TEXT * 2)]})

    provider = all_providers(settings)["remotive"]
    synchronise(session_factory, settings, provider, "manual", None, offline(changed))
    retriever.sync(db)
    assert [job.source_name for job in embedded] == ["Remotive"]


def test_public_catalogue_information(anonymous, catalogue):
    statistics = anonymous.get("/api/jobs/statistics").json()
    assert statistics["active_jobs"] == statistics["new_last_24_hours"] == 5
    assert statistics["demo_jobs"] >= 100
    assert {s["name"]: s["count"] for s in statistics["by_source"]} == {
        "Arbeitnow": 2, "Himalayas": 2, "Remotive": 1,
    }  # fmt: skip
    status = {s["key"]: s["status"] for s in anonymous.get("/api/jobs/sources").json()}
    assert status == {
        "himalayas": "operational", "arbeitnow": "operational", "remotive": "operational",
        "jobicy": "not_synchronised", "adzuna": "awaiting_configuration",
        "jooble": "awaiting_configuration",
    }  # fmt: skip
    overall = anonymous.get("/api/jobs/sync/status").json()
    assert (overall["active_jobs"], overall["running"]) == (5, False)


def test_without_real_jobs_demo_jobs_are_not_a_silent_substitute(client, db, retriever):
    job_service.seed_demo_jobs(db, retriever)
    assert client.get("/api/jobs").json()["total"] == 0
    assert find(client, "python developer")["total"] == 0
    assert find(client, "python developer", demo=True)["total"] > 0
    upload_resume(client)
    assert client.post("/api/recommendations/generate").json()["generated"] == 0


class TestAdministration:
    def test_needs_administrator_rights(self, client, anonymous):
        for method, path in [
            ("get", "/api/admin/jobs/providers"),
            ("put", "/api/admin/jobs/providers/arbeitnow"),
            ("post", "/api/admin/jobs/sync"),
            ("get", "/api/admin/jobs/sync/logs"),
        ]:
            assert getattr(client, method)(path).status_code == 403, path
            assert getattr(anonymous, method)(path).status_code in (401, 403), path
        assert client.get("/api/auth/me").json()["is_admin"] is False

    def test_rights_cannot_be_requested(self, anonymous):
        data = {"name": "X", "email": "x@example.com", "password": "correct-horse"}
        response = anonymous.post("/api/auth/register", json={**data, "is_admin": True})
        assert response.status_code == 422 or not response.json()["user"]["is_admin"]

    def test_overview_has_no_credentials(self, admin, catalogue, settings):
        settings.adzuna_app_id = "public-id"
        response = admin.get("/api/admin/jobs/providers")
        providers = {p["key"]: p for p in response.json()}
        assert providers["adzuna"]["missing_settings"] == ["ADZUNA_APP_KEY"]
        assert "public-id" not in response.text
        assert providers["arbeitnow"]["last_run"]["created"] == 2
        assert not providers["arbeitnow"]["overdue"]

    def test_disable_and_enable(self, admin, db, settings):
        response = admin.put("/api/admin/jobs/providers/arbeitnow", json={"enabled": False})
        assert {p["key"]: p["status"] for p in response.json()}["arbeitnow"] == "disabled"
        assert "arbeitnow" not in catalogue_service.providers_to_sync(db, settings, None, False)
        response = admin.put("/api/admin/jobs/providers/nothing", json={"enabled": False})
        assert response.status_code == 404

    @pytest.fixture
    def fake_network(self, monkeypatch):
        monkeypatch.setattr(
            admin_route,
            "run_selected",
            lambda factory, settings, keys: run_selected(factory, settings, keys, offline(respond)),
        )

    def test_manual_synchronisation_and_log(self, admin, fake_network, retriever):
        response = admin.post("/api/admin/jobs/sync", json={"provider": "arbeitnow"})
        assert (response.status_code, response.json()) == (202, {"started": ["arbeitnow"]})
        assert admin.get("/api/jobs").json()["total"] == 2
        assert len(retriever.vectors.job_hashes) == 2
        logs = admin.get("/api/admin/jobs/sync/logs").json()
        assert (logs["total"], logs["items"][0]["trigger"]) == (1, "manual")
        assert admin.get("/api/admin/jobs/sync/logs", params={"status": "failed"}).json()[
            "total"
        ] == 0  # fmt: skip
        assert admin.post("/api/admin/jobs/sync", json={"provider": "x"}).status_code == 404

    def test_external_scheduler_with_a_token(self, anonymous, settings, fake_network):
        def call(token):
            return anonymous.post(
                "/api/admin/jobs/sync",
                json={"provider": "arbeitnow", "only_due": True},
                headers={"X-Sync-Token": token},
            )

        assert call("").status_code == 401  # no token is configured
        settings.job_sync_token = type(settings.jwt_secret)("s" * 40)
        assert call("wrong").status_code == 401
        assert call("s" * 40).json() == {"started": ["arbeitnow"]}
        assert call("s" * 40).json() == {"started": []}  # not due again
        assert anonymous.get(
            "/api/admin/jobs/providers", headers={"X-Sync-Token": "s" * 40}
        ).status_code == 401  # fmt: skip


class TestLiveSearch:
    @pytest.fixture(autouse=True)
    def fake_network(self, monkeypatch):
        def fake(factory, settings, provider, trigger, query, _options=None):
            return synchronise(factory, settings, provider, trigger, query, offline(respond))

        monkeypatch.setattr(catalogue_service, "synchronise", fake)

    def ask(self, client, query="Data Analyst Intern in India"):
        return client.post("/api/jobs/search/live", json={"query": query})

    def test_finds_and_stores_new_jobs(self, client):
        body = self.ask(client).json()
        assert body == {
            "sources": [{"name": "Himalayas", "status": "searched", "found": 2, "new": 2}],
            "found": 2,
            "new": 2,
        }
        assert find(client, "Data Analyst Intern in India")["total"] >= 1
        again = self.ask(client).json()
        assert again["sources"][0]["status"] == "recently_searched"

    def test_log_does_not_identify_the_user(self, admin):
        self.ask(admin)
        [entry] = admin.get("/api/admin/jobs/sync/logs").json()["items"]
        assert entry["query"] == "data analyst · IN · internship"
        assert not any("user" in key for key in entry)

    def test_limits(self, client):
        for number in range(10):
            assert self.ask(client, f"developer {number}").status_code == 200
        assert self.ask(client, "one more").status_code == 429

    def test_can_be_switched_off(self, client, settings):
        settings.job_live_search_enabled = False
        assert self.ask(client).status_code == 403

    def test_busy_provider_is_reported(self, client, db):
        db.add(ProviderState(provider="himalayas", enabled=True, consecutive_failures=0,
                             locked_at=utcnow()))  # fmt: skip
        db.commit()
        assert self.ask(client).json()["sources"][0]["status"] == "unavailable"
