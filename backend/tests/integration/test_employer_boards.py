"""Employer boards: synchronisation, the directory and precedence over job boards."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.jobs import directory
from app.jobs.ingestion import synchronise
from app.jobs.link_check import check_links
from app.jobs.providers import all_providers
from app.models import CompanyBoard, Job, User, utcnow
from tests.employer_payloads import greenhouse_job, lever_job
from tests.provider_payloads import LONG_TEXT, arbeitnow_job, offline


class Web:
    """Greenhouse boards by identifier, next to one job board."""

    def __init__(self):
        self.boards = {"acme": [greenhouse_job(1)]}
        self.arbeitnow = []

    def __call__(self, request):
        host, path = request.url.host, request.url.path
        if host == "www.arbeitnow.com":
            return httpx.Response(200, json={"data": self.arbeitnow, "links": {"next": None}})
        if host == "boards-api.greenhouse.io":
            jobs = self.boards.get(path.split("/")[3])
            if isinstance(jobs, int):
                return httpx.Response(jobs)
            return httpx.Response(200, json={"jobs": jobs}) if jobs is not None else _missing()
        if host == "api.lever.co":
            return httpx.Response(200, json=[lever_job()])
        return _missing()


def _missing():
    return httpx.Response(404)


@pytest.fixture
def web():
    return Web()


@pytest.fixture
def board(db):
    def add(identifier="acme", company="Acme", ats="greenhouse"):
        row = CompanyBoard(company=company, careers_url=f"https://{identifier}.example/careers",
                           ats=ats, identifier=identifier, sector="", note="", enabled=True,
                           status="unverified", published_jobs=0, relevant_jobs=0)  # fmt: skip
        db.add(row)
        db.commit()
        return row

    return add


@pytest.fixture
def sync(session_factory, settings, web, db):
    def run(key="greenhouse"):
        provider = all_providers(settings)[key]
        result = synchronise(session_factory, settings, provider, "manual", None, offline(web))
        db.expire_all()
        return result

    return run


def jobs(db, **values):
    return list(db.scalars(select(Job).filter_by(**values).order_by(Job.id)))


class TestSynchronisation:
    def test_stores_where_a_job_comes_from(self, sync, board, db):
        row = board()
        assert sync().status == "success"
        [job] = jobs(db)
        assert (job.source_type, job.ats_provider) == ("ATS_EMPLOYER", "greenhouse")
        assert job.employer_careers_url == "https://acme.example/careers"
        assert job.original_application_url == "https://job-boards.greenhouse.io/acme/jobs/1"
        assert (job.external_job_id, job.department) == ("acme:1", "Engineering")
        assert (job.city_names, job.india_eligible) == (["Bengaluru"], True)
        assert (row.status, row.published_jobs, row.relevant_jobs) == ("active", 1, 1)
        assert row.verified_at is not None

    def test_without_employers_nothing_is_requested(self, sync):
        assert sync() is None

    def test_one_broken_board_neither_stops_nor_closes_the_others(self, sync, board, web, db):
        first, second = board(), board("beta", "Beta")
        web.boards["beta"] = [greenhouse_job(7, title="Data Engineer")]
        sync()
        web.boards |= {"acme": 503, "beta": [greenhouse_job(8, title="ML Engineer")]}
        run = sync()
        assert (run.status, run.deactivated) == ("partial", 1)
        state = {job.title: job.is_active for job in jobs(db)}
        assert state == {"Software Engineer": True, "Data Engineer": False, "ML Engineer": True}
        assert (first.status, second.status) == ("failing", "active")

    def test_a_board_that_disappeared_is_not_asked_again(self, sync, board, web):
        row = board()
        del web.boards["acme"]
        assert sync().status == "failed"
        assert row.status == "not_found"
        assert sync() is None

    def test_equal_titles_at_different_employers_or_places_stay_apart(self, sync, board, web, db):
        board()
        board("beta", "Beta")
        web.boards["acme"] = [
            greenhouse_job(1),
            greenhouse_job(2, location={"name": "Pune, India"}),
        ]
        web.boards["beta"] = [greenhouse_job(3)]
        sync()
        assert len(jobs(db)) == 3


class TestPrecedence:
    """The employer's own listing wins over the copy on a job board."""

    COPY = {"title": "Software Engineer", "company_name": "Acme", "location": "Bengaluru"}  # noqa: RUF012

    @pytest.mark.parametrize("order", [("arbeitnow", "greenhouse"), ("greenhouse", "arbeitnow")])
    def test_one_job_with_both_sources_and_the_employer_link(self, sync, board, web, db, order):
        board()
        web.arbeitnow = [arbeitnow_job(**self.COPY)]
        for key in order:
            sync(key)
        [job] = jobs(db)
        assert job.source_type == "ATS_EMPLOYER"
        assert job.original_application_url.startswith("https://job-boards.greenhouse.io/")
        assert {s.source_type for s in job.sources} == {"ATS_EMPLOYER", "JOB_AGGREGATOR"}

    def test_a_job_that_its_employer_closed_stays_closed(self, sync, board, web, db):
        board()
        web.arbeitnow = [arbeitnow_job(**self.COPY)]
        web.boards["acme"] = [greenhouse_job(1), greenhouse_job(2, title="Designer")]
        sync()
        sync("arbeitnow")
        web.boards["acme"] = [greenhouse_job(2, title="Designer")]
        sync()
        sync("arbeitnow")
        [job] = jobs(db, title="Software Engineer")
        assert not job.is_active

    def test_a_different_text_is_not_merged(self, sync, board, web, db):
        board()
        other = "<p>Maintain an old warehouse application and answer questions by phone.</p>" * 3
        web.arbeitnow = [arbeitnow_job(**{**self.COPY, "description": other})]
        sync()
        sync("arbeitnow")
        assert len(jobs(db)) == 2


class TestDirectory:
    def test_seed_is_repeatable_and_keeps_changes(self, db):
        added = directory.seed(db)
        assert added >= 100
        row = db.scalars(select(CompanyBoard).where(CompanyBoard.ats.is_not(None))).first()
        row.enabled = False
        db.commit()
        assert directory.seed(db) == 0
        assert not db.get(CompanyBoard, row.id).enabled

    def test_seeded_entries_are_complete(self):
        entries = directory._seed_entries()
        assert len({entry["company"].lower() for entry in entries}) == len(entries)
        for entry in entries:
            if entry.get("ats"):
                assert entry["ats"] in directory._CLASSES
                assert directory.IDENTIFIER.fullmatch(entry["identifier"])
            else:
                assert entry["careers_url"].startswith("https://") and entry["note"]

    @pytest.fixture
    def admin(self, client, db, web, monkeypatch):
        db.scalars(select(User)).one().is_admin = True
        db.commit()
        original = directory.verify
        transport = httpx.MockTransport(web)
        monkeypatch.setattr(
            directory, "verify", lambda settings, row, _=None: original(settings, row, transport)
        )
        return client

    def test_only_verified_boards_are_added(self, admin):
        url = "/api/admin/jobs/companies"
        data = {"company": "Acme", "ats": "greenhouse", "identifier": "acme"}
        created = admin.post(url, json=data)
        assert (created.status_code, created.json()["status"]) == (201, "active")
        assert created.json()["published_jobs"] == 1
        assert admin.post(url, json=data).status_code == 409
        for change in (
            {"identifier": "nobody"}, {"identifier": "../x"}, {"ats": "workday"},
            {"careers_url": "javascript:alert(1)"},
        ):  # fmt: skip
            response = admin.post(url, json={**data, "company": "Other", **change})
            assert response.status_code == 422, change
        assert [row["company"] for row in admin.get(url).json()] == ["Acme"]

    def test_switch_and_verify(self, admin, web):
        url = "/api/admin/jobs/companies"
        data = {"company": "Acme", "ats": "greenhouse", "identifier": "acme"}
        number = admin.post(url, json=data).json()["id"]
        assert not admin.put(f"{url}/{number}", json={"enabled": False}).json()["enabled"]
        del web.boards["acme"]
        assert admin.post(f"{url}/{number}/verify").json()["status"] == "not_found"
        assert admin.post(f"{url}/999/verify").status_code == 404

    def test_needs_an_administrator(self, client, anonymous):
        assert client.get("/api/admin/jobs/companies").status_code == 403
        assert anonymous.get("/api/jobs/companies").json() == []


class TestLinkCheck:
    NOW = utcnow()

    @pytest.fixture
    def job(self, db):
        row = Job(title="T", company="C", description=LONG_TEXT, category="Other",
                  source_name="x", content_hash="h", dedupe_key="k", source_type="ATS_EMPLOYER",
                  original_application_url="https://jobs.example.com/1")  # fmt: skip
        db.add(row)
        db.commit()
        return row

    def check(self, db, status, days=0, robots=""):
        def respond(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text=robots)
            return httpx.Response(status)

        return check_links(db, self.NOW + timedelta(days=days), httpx.MockTransport(respond))

    def test_only_repeated_not_found_counts(self, db, job):
        assert self.check(db, 404) == 0
        assert job.link_status is None
        assert self.check(db, 404) == 0  # not asked again within a day
        assert job.link_failures == 1
        assert self.check(db, 404, days=2) == 1
        assert (job.link_status, job.is_active) == ("broken", True)
        self.check(db, 200, days=10)
        assert (job.link_status, job.link_failures) == ("ok", 0)

    @pytest.mark.parametrize("status", [403, 429, 500])
    def test_other_answers_prove_nothing(self, db, job, status):
        for days in (0, 8, 16):
            self.check(db, status, days)
        assert (job.link_status, job.link_failures) == (None, 0)

    def test_robots_are_respected(self, db, job):
        self.check(db, 404, robots="User-agent: *\nDisallow: /")
        assert job.link_failures == 0

    def test_private_addresses_are_never_requested(self):
        from app.jobs.link_check import _is_public

        assert not _is_public("127.0.0.1")
        assert not _is_public("10.0.0.5")
        assert not _is_public("localhost")
