"""Filters, queries, recommendations and statistics for candidates in India."""

import pytest
from sqlalchemy import select

from app.models import Job
from tests.conftest import upload_resume

TEXT = "Work with Python and SQL on {}. You write tests, review code and talk to our users."


@pytest.fixture
def catalogue(db, retriever):
    def add(title, location, country="India", *, remote=None, india=True, scope=None, **values):
        number = len(db.new) + 1
        db.add(
            Job(title=title, company=f"Company {number}", location=location, country=country,
                remote_status=remote, remote_scope=scope, india_eligible=india,
                description=TEXT.format(title), required_skills=["Python", "SQL"],
                category="Other", source_name="Test", content_hash=f"h{number}",
                dedupe_key=f"k{number}",
                **{"source_type": "JOB_AGGREGATOR", **values})
        )  # fmt: skip

    ats = {"source_type": "ATS_EMPLOYER"}
    blr = {"cities": "Bengaluru", "states": "Karnataka"}
    add("Python Developer Intern", "Bengaluru", experience_level="intern",
        employment_type="internship", **blr, **ats)  # fmt: skip
    add("Senior Python Developer", "Bengaluru", experience_level="senior", **blr, **ats)
    add("Data Analyst", "Hyderabad", experience_level="entry", cities="Hyderabad",
        states="Telangana")  # fmt: skip
    add("AI Engineer", "Chennai", experience_level="junior", cities="Chennai",
        states="Tamil Nadu")  # fmt: skip
    add("NLP Research Intern", "Pune", experience_level="intern", employment_type="internship",
        cities="Pune", states="Maharashtra")  # fmt: skip
    add("Backend Developer", "Pune", experience_level="junior", cities="Pune",
        states="Maharashtra")  # fmt: skip
    add("Machine Learning Engineer", "Worldwide", None, remote="remote", scope="worldwide")
    add("Machine Learning Lead", "USA", "United States", remote="remote", india=False,
        scope="countries")  # fmt: skip
    add("Machine Learning Developer", None, None, remote="remote", india=None, scope="unknown")
    add("Graduate Engineer Trainee", "Kochi", experience_level="entry", cities="Kochi",
        states="Kerala", is_graduate_program=True)  # fmt: skip
    db.commit()
    retriever.sync(db)


def listed(client, **params):
    response = client.get("/api/jobs", params=params)
    assert response.status_code == 200, response.text
    return [job["title"] for job in response.json()["items"]]


@pytest.mark.usefixtures("catalogue")
class TestFilters:
    def test_market(self, anonymous):
        assert len(listed(anonymous)) == 10
        everything = listed(anonymous, market="india")
        assert len(everything) == 8
        assert not {"Machine Learning Lead", "Machine Learning Developer"} & set(everything)
        assert len(listed(anonymous, market="in_india")) == 7
        assert listed(anonymous, market="remote_india") == ["Machine Learning Engineer"]
        assert listed(anonymous, remote_scope="unknown") == ["Machine Learning Developer"]

    def test_place_source_and_level(self, anonymous):
        assert set(listed(anonymous, city="Pune")) == {"NLP Research Intern", "Backend Developer"}
        assert listed(anonymous, state="Kerala") == ["Graduate Engineer Trainee"]
        assert len(listed(anonymous, source_type="direct")) == 2
        assert len(listed(anonymous, source_type="aggregator")) == 8
        assert listed(anonymous, graduate_program=True) == ["Graduate Engineer Trainee"]
        assert "Senior Python Developer" not in listed(anonymous, early_career=True)

    def test_early_career_leaves_out_jobs_that_ask_for_years(self, anonymous, db):
        job = db.scalar(select(Job).where(Job.title == "Data Analyst"))
        for years, expected in ((2, True), (3, False)):
            job.min_years = years
            db.commit()
            assert ("Data Analyst" in listed(anonymous, early_career=True)) is expected
        assert len(listed(anonymous, experience_level="junior")) == 2
        assert anonymous.get("/api/jobs", params={"market": "mars"}).status_code == 422

    def test_priority_order(self, anonymous):
        titles = listed(anonymous, sort="priority")
        assert titles[0] == "Python Developer Intern"  # India, internship, from the employer
        assert titles[-2:] == ["Machine Learning Developer", "Machine Learning Lead"]
        assert titles.index("Machine Learning Engineer") == 7

    def test_facets(self, anonymous):
        facets = anonymous.get("/api/jobs/facets").json()
        assert facets["cities"] == ["Bengaluru", "Chennai", "Hyderabad", "Kochi", "Pune"]
        assert "Karnataka" in facets["states"]


@pytest.mark.usefixtures("catalogue")
@pytest.mark.parametrize(
    ("query", "first"),
    [
        ("Python developer internship in Bengaluru", "Python Developer Intern"),
        ("Data analyst fresher jobs in Hyderabad", "Data Analyst"),
        ("AI engineer entry-level jobs in India", "AI Engineer"),
        ("NLP research internships", "NLP Research Intern"),
        ("Junior backend developer in Pune", "Backend Developer"),
        ("Remote machine learning jobs open to India", "Machine Learning Engineer"),
    ],
)
def test_queries_from_the_requirements(anonymous, query, first):
    body = {"query": query, "filters": {"market": "india"}}
    result = anonymous.post("/api/jobs/search", json=body).json()
    assert result["items"][0]["job"]["title"] == first
    assert result["interpretation"]["relaxation"] is None


@pytest.mark.usefixtures("catalogue")
class TestRecommendations:
    def profile(self, client, **changes):
        upload_resume(client)
        profile = client.get("/api/resume/profile").json()
        editable = {
            key: value for key, value in profile.items()
            if key not in {
                "name", "email", "skills_by_category", "resume_filename", "resume_uploaded_at",
                "updated_at", "is_matchable", "experience_summary", "extraction_confidence",
            }
        }  # fmt: skip
        response = client.put("/api/resume/profile", json={**editable, **changes})
        assert response.status_code == 200, response.text
        client.post("/api/recommendations/generate")
        return client.get("/api/recommendations", params={"page_size": 50}).json()["items"]

    def test_a_fresher(self, client):
        items = self.profile(client, experience_level="entry", years_experience=0)
        titles = [item["job"]["title"] for item in items]
        assert "Senior Python Developer" not in titles
        assert "Machine Learning Lead" not in titles  # not open to India
        assert "Machine Learning Developer" in titles  # unknown is shown ...
        unknown = next(i for i in items if i["job"]["title"] == "Machine Learning Developer")
        location = next(p for p in unknown["priorities"] if p["key"] == "india_location")
        assert location["points"] == 0  # ... but gets no priority
        assert "does not say" in location["detail"]
        ranks = [item["rank_score"] for item in items]
        assert ranks == sorted(ranks, reverse=True)
        for item in items:
            points = sum(part["points"] for part in item["priorities"])
            assert item["rank_score"] == pytest.approx(item["score"] + points, abs=0.11)

    def test_strict_preference(self, client):
        items = self.profile(
            client, experience_level="intern", years_experience=0, strict_experience=True,
            preferred_job_types=["internship"],
        )  # fmt: skip
        stated = {i["job"]["experience_level"] for i in items} - {None}
        assert stated <= {"intern", "entry"}
        assert {i["job"]["employment_type"] for i in items} <= {"internship", None}

    def test_a_country_that_the_candidate_names(self, client):
        items = self.profile(
            client, experience_level="lead", years_experience=10,
            preferred_locations=["United States"],
        )  # fmt: skip
        assert "Machine Learning Lead" in [item["job"]["title"] for item in items]


@pytest.mark.usefixtures("catalogue")
def test_statistics_come_from_the_database(anonymous):
    statistics = anonymous.get("/api/jobs/statistics").json()
    expected = {
        "active_jobs": 10, "in_india_jobs": 7, "remote_india_jobs": 1, "remote_unknown_jobs": 1,
        "direct_employer_jobs": 2, "aggregator_jobs": 8, "early_career_jobs": 6,
    }  # fmt: skip
    assert {key: statistics[key] for key in expected} == expected
    assert {c["name"]: c["count"] for c in statistics["by_city"]} == {
        "Bengaluru": 2, "Pune": 2, "Chennai": 1, "Hyderabad": 1, "Kochi": 1,
    }  # fmt: skip
