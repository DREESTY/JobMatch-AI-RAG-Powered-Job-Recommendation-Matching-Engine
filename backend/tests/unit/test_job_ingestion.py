import httpx
import pytest

from app.core.errors import UnprocessableError, UpstreamError
from app.jobs.ingestion import fetch_arbeitnow, parse_csv
from app.jobs.preprocessing import build_job, classify_category, html_to_text
from app.schemas.jobs import JobCreate
from app.services.job_service import DEMO_JOBS_PATH, interpret_query
from tests.builders import JOBS_CSV, job_payload


class TestCsv:
    def test_parses_all_columns(self):
        parsed = parse_csv(JOBS_CSV.encode())
        assert parsed.errors == []
        first = parsed.jobs[0]
        assert first.title == "Data Analyst"
        assert first.required_skills == ["SQL", "Excel", "Python"]
        assert (first.min_years, first.max_years) == (1, 3)

    def test_accepts_common_column_names_and_a_byte_order_mark(self):
        content = (
            "\ufeffJob Title,Company Name,City,Job Description,Skills,Seniority,Job Type\n"
            'Tester,Acme,Pune,"Test the web application before every release","Selenium, Jira",'
            "Entry level,Full-time\n"
        )
        [job] = parse_csv(content.encode()).jobs
        assert job.required_skills == ["Selenium", "Jira"]
        assert job.experience_level == "entry"
        assert job.employment_type == "full_time"

    def test_reports_bad_rows_and_keeps_good_ones(self):
        content = (
            "title,company,location,description,min_years,source_url\n"
            "Dev,Acme,Pune,A sufficiently long job description,2,https://example.com/1\n"
            "Dev,,Pune,A sufficiently long job description,2,\n"
            "Dev,Acme,Pune,too short,2,\n"
            "Dev,Acme,Pune,A sufficiently long job description,many,\n"
            "Dev,Acme,Pune,A sufficiently long job description,2,javascript:alert(1)\n"
        )
        parsed = parse_csv(content.encode())
        assert len(parsed.jobs) == 1
        assert [error.row for error in parsed.errors] == [3, 4, 5, 6]
        assert parsed.errors[0].message.startswith("company")
        assert parsed.errors[3].message.startswith("source_url")

    @pytest.mark.parametrize(
        ("content", "message"),
        [
            (b"", "empty"),
            (b"title,company\nDev,Acme\n", "missing columns: description, location"),
            (b"title,company,location,description\n", "no job rows"),
            (b"PK\x03\x04\x00\x00", "not a text CSV"),
        ],
    )
    def test_rejects_unusable_files(self, content, message):
        with pytest.raises(UnprocessableError, match=message):
            parse_csv(content)


class TestPreprocessing:
    def test_derives_missing_fields_from_the_description(self):
        job = build_job(
            JobCreate(
                title="Senior Python Developer",
                company="Acme",
                location="Remote",
                description="""Requirements:
- 5+ years of professional experience
- Python and PostgreSQL
- Bachelor's or Master's degree
Nice to have:
- Kubernetes
- Python""",
            ),
            source="test",
        )
        assert job.required_skills == ["Python", "PostgreSQL"]
        assert job.preferred_skills == ["Kubernetes"]
        assert (job.min_years, job.max_years) == (5, None)
        assert job.experience_level == "senior"
        assert job.education_level == "bachelor"
        assert job.is_remote
        assert job.employment_type == "full_time"
        assert job.category == "Software Engineering"

    def test_explicit_values_win(self):
        data = JobCreate(**job_payload(
            required_skills=["golang"], experience_level="lead", employment_type="contract",
        ))  # fmt: skip
        job = build_job(data, source="test")
        assert job.required_skills == ["Go"]
        assert (job.experience_level, job.employment_type) == ("lead", "contract")

    @pytest.mark.parametrize(
        ("title", "category"),
        [
            ("Machine Learning Engineer", "AI & Machine Learning"),
            ("Data Engineer", "Data Engineering"),
            ("QA Automation Engineer", "Quality Assurance"),
            ("Business Analyst", "Product & Management"),
            ("BI Analyst", "Analytics"),
            ("Frontend Developer", "Software Engineering"),
            ("Pastry Chef", "Other"),
        ],
    )
    def test_category(self, title, category):
        assert classify_category(title) == category

    def test_html_is_reduced_to_text(self):
        markup = "&lt;p&gt;We &amp;amp; you&lt;/p&gt;&lt;ul&gt;&lt;li&gt;SQL&lt;/li&gt;&lt;/ul&gt;"
        assert html_to_text(markup) == "We & you\n\n- SQL"
        assert html_to_text("<script>alert(1)</script><p>Safe</p>") == "Safe"


class TestArbeitnow:
    posting = {  # noqa: RUF012
        "title": "Python Engineer",
        "company_name": "Acme",
        "location": "Berlin",
        "remote": True,
        "url": "https://www.arbeitnow.com/jobs/1",
        "tags": ["Engineering"],
        "description": "<p>Python, Docker and PostgreSQL for our web platform team.</p>",
    }

    def client(self, *pages) -> httpx.Client:
        def respond(request: httpx.Request) -> httpx.Response:
            page = int(request.url.params["page"])
            return httpx.Response(200, json={"data": pages[page - 1] if page <= len(pages) else []})

        return httpx.Client(transport=httpx.MockTransport(respond))

    def test_filters_by_query_and_keeps_the_source_link(self):
        baker = {**self.posting, "title": "Baker", "description": "<p>Bake bread every day.</p>"}
        [job] = fetch_arbeitnow("python", 10, self.client([baker, self.posting]))
        assert job.title == "Python Engineer"
        assert job.is_remote
        assert job.source_url == "https://www.arbeitnow.com/jobs/1"

    def test_without_query_only_technical_jobs_and_limit(self):
        baker = {**self.posting, "title": "Baker", "description": "<p>Bake bread every day.</p>"}
        jobs = fetch_arbeitnow("", 2, self.client([baker, self.posting], [self.posting] * 5))
        assert [job.title for job in jobs] == ["Python Engineer"] * 2

    @pytest.mark.parametrize(
        "response",
        [httpx.Response(500), httpx.Response(200, text="<html>"), httpx.Response(200, json={})],
    )
    def test_upstream_problems_become_one_error_type(self, response):
        client = httpx.Client(transport=httpx.MockTransport(lambda _: response))
        with pytest.raises(UpstreamError):
            fetch_arbeitnow("python", 5, client)


def test_demo_dataset_is_valid_varied_and_labelled():
    parsed = parse_csv(DEMO_JOBS_PATH.read_bytes())
    assert parsed.errors == []
    jobs = [build_job(job, source="demo") for job in parsed.jobs]
    assert len(jobs) >= 100
    assert len({job.category for job in jobs}) >= 10
    assert {job.experience_level for job in jobs} == {"intern", "entry", "mid", "senior", "lead"}
    assert len({job.content_hash for job in jobs}) == len(jobs)
    assert all(job.company.endswith("(Demo)") for job in jobs)


class TestQueryInterpretation:
    locations = ["Pune, India", "Remote - India", "London, UK"]  # noqa: RUF012

    def test_examples_from_the_requirements(self):
        first = interpret_query("Find entry-level Python developer jobs.", self.locations)
        assert (first.skills, first.experience_level) == (["Python"], "entry")
        second = interpret_query(
            "Find data analyst internships requiring SQL and Python.", self.locations
        )
        assert second.skills == ["SQL", "Python"]
        assert (second.employment_type, second.experience_level) == ("internship", None)
        third = interpret_query(
            "Find AI/ML roles suitable for candidates with NLP experience.", self.locations
        )
        assert set(third.skills) == {"Machine Learning", "NLP"}
        assert third.experience_level is None

    def test_location_remote_and_lowercase_skills(self):
        result = interpret_query("remote react and go jobs in india", self.locations)
        assert result.skills == ["React", "Go"]
        assert (result.location, result.remote) == ("India", True)
