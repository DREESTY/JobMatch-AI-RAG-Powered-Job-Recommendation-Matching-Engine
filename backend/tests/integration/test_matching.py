import pytest
from sqlalchemy.exc import OperationalError

from app.database.session import get_db
from app.llm.client import LLMError, get_llm_client
from tests.builders import job_payload
from tests.conftest import ingest_csv, upload_resume
from tests.integration.test_resume_and_profile import editable
from tests.unit.test_explanations import FakeLLM, content


def recommendations(client, **params):
    response = client.get("/api/recommendations", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_resume_to_ranked_recommendations(ready_client):
    page = recommendations(ready_client)
    assert page["total"] == 5
    assert not page["is_stale"]
    scores = [item["score"] for item in page["items"]]
    assert scores == sorted(scores, reverse=True)
    best, worst = page["items"][0], page["items"][-1]
    assert best["job"]["title"] == "Data Analyst"
    assert best["skill_match_percent"] == 100
    assert worst["job"]["title"] == "Senior iOS Developer"
    assert set(worst["missing_skills"]) == {"Swift", "iOS", "Git"}


def test_recommendation_filters(ready_client):
    def listed(**params):
        return [i["job"]["title"] for i in recommendations(ready_client, **params)["items"]]

    assert listed(title="devops") == ["DevOps Engineer"]
    assert listed(company="gamma", employment_type="full_time") == ["Machine Learning Engineer"]
    assert listed(experience_level="intern") == ["Data Analyst Intern"]
    best = recommendations(ready_client)["items"][0]["score"]
    assert listed(min_score=best) == ["Data Analyst"]
    assert len(listed(page=2, page_size=4)) == 1


def test_generating_needs_a_profile(client):
    response = client.post("/api/recommendations/generate")
    assert response.status_code == 409
    assert response.json()["code"] == "profile_required"
    assert client.get("/api/analysis/skill-gaps").status_code == 409


def test_generating_without_jobs_gives_an_empty_result(client):
    upload_resume(client)
    body = client.post("/api/recommendations/generate").json()
    assert (body["generated"], body["jobs_considered"], body["top_score"]) == (0, 0, None)
    assert recommendations(client)["total"] == 0
    assert client.get("/api/analysis/skill-gaps").json()["jobs_analysed"] == 0
    dashboard = client.get("/api/analysis/dashboard").json()
    assert (dashboard["recommended_jobs"], dashboard["average_score"]) == (0, None)


def test_results_become_stale_when_profile_jobs_or_weights_change(ready_client):
    def stale_then_regenerate() -> bool:
        stale = recommendations(ready_client)["is_stale"]
        ready_client.post("/api/recommendations/generate")
        assert not recommendations(ready_client)["is_stale"]
        return stale

    profile = editable(ready_client.get("/api/resume/profile").json())
    ready_client.put("/api/resume/profile", json=profile)
    assert not recommendations(ready_client)["is_stale"]  # saved without changes
    profile["skills"].append("Kubernetes")
    ready_client.put("/api/resume/profile", json=profile)
    assert stale_then_regenerate()
    ready_client.post("/api/jobs", json=job_payload(title="New Job"))
    assert stale_then_regenerate()
    settings = ready_client.get("/api/account/settings").json()
    settings["ranking_weights"]["semantic"] = 0.9
    ready_client.put("/api/account/settings", json=settings)
    assert stale_then_regenerate()


def test_custom_weights_change_scores_and_can_be_reset(ready_client):
    before = recommendations(ready_client)["items"]
    weights = {
        "semantic": 0, "required_skills": 1, "preferred_skills": 0, "experience": 0,
        "education": 0, "location": 0, "level": 0,
    }  # fmt: skip
    body = {"ai_explanations_enabled": True, "ranking_weights": weights}
    updated = ready_client.put("/api/account/settings", json=body).json()
    assert not updated["uses_default_weights"]
    ready_client.post("/api/recommendations/generate")
    after = recommendations(ready_client)["items"]
    assert after[0]["score"] == 100
    assert [i["score"] for i in after] != [i["score"] for i in before]

    reset = ready_client.put("/api/account/settings", json={**body, "ranking_weights": None})
    assert reset.json()["uses_default_weights"]
    invalid = {**body, "ranking_weights": {**weights, "required_skills": 0}}
    assert ready_client.put("/api/account/settings", json=invalid).status_code == 422


def test_recommendation_to_detailed_analysis(ready_client):
    item = recommendations(ready_client)["items"][0]
    analysis = ready_client.get(f"/api/recommendations/{item['job']['id']}").json()
    match = analysis["match"]
    assert match["score"] == item["score"]
    assert {c["key"] for c in match["components"]} >= {"semantic", "required_skills", "education"}
    assert match["education_compatibility"] == "meets"
    assert analysis["evidence"]
    resume = ready_client.get("/api/resume/profile").json()
    source = " ".join(e["description"] for e in resume["experience"] + resume["projects"])
    source += resume["summary"]
    assert analysis["evidence"][0]["resume_text"] in source
    assert analysis["evidence"][0]["job_text"] in analysis["job"]["description"]
    assert analysis["explanation"]["generated_by"] == "rules"
    assert not analysis["llm_available"]


def test_analysis_errors(ready_client, new_client):
    assert ready_client.get("/api/recommendations/99999").status_code == 404
    assert ready_client.get("/api/recommendations/abc").status_code == 422
    assert ready_client.post("/api/analysis/match", json={"job_id": 99999}).status_code == 404
    job_id = recommendations(ready_client)["items"][0]["job"]["id"]
    other = new_client("other@example.com")
    assert other.get(f"/api/recommendations/{job_id}").status_code == 404


class TestAiExplanations:
    @pytest.fixture
    def llm(self, app):
        llm = FakeLLM(content())
        app.dependency_overrides[get_llm_client] = lambda: llm
        return llm

    @pytest.fixture
    def job_id(self, ready_client):
        return recommendations(ready_client)["items"][0]["job"]["id"]

    def explain(self, client, job_id, **options):
        response = client.post("/api/analysis/match", json={"job_id": job_id, **options})
        assert response.status_code == 200
        return response.json()["explanation"]

    def test_is_generated_once_and_cached(self, ready_client, job_id, llm):
        detail = ready_client.get(f"/api/recommendations/{job_id}").json()
        assert detail["llm_available"]
        assert detail["explanation"]["generated_by"] == "rules"
        assert len(llm.prompts) == 0
        assert self.explain(ready_client, job_id)["generated_by"] == "llm"
        assert self.explain(ready_client, job_id)["generated_by"] == "llm"
        detail = ready_client.get(f"/api/recommendations/{job_id}").json()
        assert detail["explanation"]["generated_by"] == "llm"
        assert len(llm.prompts) == 1
        self.explain(ready_client, job_id, refresh=True)
        assert len(llm.prompts) == 2

    def test_cache_expires_with_the_profile(self, ready_client, job_id, llm):
        self.explain(ready_client, job_id)
        profile = editable(ready_client.get("/api/resume/profile").json())
        ready_client.put("/api/resume/profile", json={**profile, "headline": "Changed"})
        detail = ready_client.get(f"/api/recommendations/{job_id}").json()
        assert detail["explanation"]["generated_by"] == "rules"

    def test_failure_falls_back_and_is_not_cached(self, ready_client, job_id, llm):
        llm.error = LLMError("down")
        explanation = self.explain(ready_client, job_id)
        assert explanation["generated_by"] == "rules"
        assert "unavailable" in explanation["notice"]
        llm.error = None
        assert self.explain(ready_client, job_id)["generated_by"] == "llm"

    def test_can_be_disabled_by_the_user(self, ready_client, job_id, llm):
        body = {"ai_explanations_enabled": False, "ranking_weights": None}
        ready_client.put("/api/account/settings", json=body)
        assert self.explain(ready_client, job_id)["generated_by"] == "rules"
        assert llm.prompts == []


def test_skill_gaps(ready_client):
    gaps = ready_client.get("/api/analysis/skill-gaps").json()
    assert gaps["jobs_analysed"] == 5
    required = {gap["skill"]: gap for gap in gaps["missing_required"]}
    assert {"Kubernetes", "PyTorch", "Swift"} <= required.keys()
    assert "SQL" not in required
    assert required["Kubernetes"]["required_in"] == 1
    assert required["Kubernetes"]["preferred_in"] == 1
    assert required["Kubernetes"]["average_score_gain"] > 0
    assert "Terraform" in {gap["skill"] for gap in gaps["missing_preferred"]}
    power_bi = next(g for g in gaps["missing_preferred"] if g["skill"] == "Power BI")
    assert power_bi["related_skills"] == ["Tableau"]
    assert "Tableau" in power_bi["recommendation"]
    docker = next(s for s in gaps["possessed"] if s["skill"] == "Docker")
    assert docker["demanded_in"] == 2
    assert not docker["demonstrated"]
    assert any("Docker" in text for text in gaps["profile_suggestions"])


def test_skill_gap_gain_matches_reality(ready_client):
    """Adding the suggested skill must raise the scores by about the predicted amount."""
    gaps = ready_client.get("/api/analysis/skill-gaps").json()
    best = gaps["top_opportunities"][0]
    before = recommendations(ready_client)["items"]
    profile = editable(ready_client.get("/api/resume/profile").json())
    profile["skills"].append(best["skill"])
    ready_client.put("/api/resume/profile", json=profile)
    ready_client.post("/api/recommendations/generate")
    after = recommendations(ready_client)["items"]
    gain = (sum(i["score"] for i in after) - sum(i["score"] for i in before)) / len(before)
    # The new skill also changes the embedded text slightly.
    assert gain == pytest.approx(best["average_score_gain"], abs=1.5)
    assert gain > 0


def test_skill_gaps_by_category(ready_client):
    params = {"category": "Cloud & DevOps"}
    gaps = ready_client.get("/api/analysis/skill-gaps", params=params).json()
    assert gaps["jobs_analysed"] == 1
    assert "PyTorch" not in {gap["skill"] for gap in gaps["missing_required"]}


def test_dashboard_is_computed_from_the_stored_results(ready_client):
    items = recommendations(ready_client)["items"]
    dashboard = ready_client.get("/api/analysis/dashboard").json()
    # The user's own CSV rows are matched, but are not counted as discovered jobs.
    assert dashboard["catalogue"]["active_jobs"] == 0
    assert dashboard["recommended_jobs"] == 5
    assert dashboard["average_score"] == pytest.approx(sum(i["score"] for i in items) / 5, abs=0.06)
    assert dashboard["top_matched_skills"][0] == {"skill": "Python", "count": 3}
    assert sum(b["count"] for b in dashboard["score_distribution"]) == 5
    assert sum(c["count"] for c in dashboard["by_category"]) == 5
    assert dashboard["recent_matches"] == items


def test_database_failure_is_reported_as_unavailable(client, app):
    class BrokenSession:
        def __getattr__(self, name):
            def fail(*_args, **_kwargs):
                raise OperationalError("SELECT secret", {}, Exception("connection refused"))

            return fail

    app.dependency_overrides[get_db] = BrokenSession
    for path in ("/api/health", "/api/jobs", "/api/auth/me"):
        response = client.get(path)
        assert response.status_code == 503, path
        assert response.json()["code"] == "database_unavailable"
        assert "secret" not in response.text


def test_deleting_a_job_removes_its_recommendation(ready_client):
    best = recommendations(ready_client)["items"][0]["job"]["id"]
    assert ready_client.delete(f"/api/jobs/{best}").status_code == 204
    page = recommendations(ready_client)
    assert page["total"] == 4
    assert page["is_stale"]


def test_ingesting_more_jobs_later_is_picked_up(client):
    upload_resume(client)
    client.post("/api/jobs", json=job_payload())
    client.post("/api/recommendations/generate")
    ingest_csv(client)
    assert client.post("/api/recommendations/generate").json()["jobs_considered"] == 6
