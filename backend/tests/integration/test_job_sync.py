"""Synchronisation from a provider response to the database, without a network."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from app.jobs import ingestion
from app.jobs.ingestion import provider_state, synchronise
from app.jobs.providers import all_providers
from app.jobs.scheduler import is_due, next_due, run_due
from app.models import Job, JobSource, ProviderState, SyncRun, User, utcnow
from tests.provider_payloads import (
    LONG_TEXT,
    arbeitnow_job,
    himalayas_job,
    jobicy_job,
    offline,
    remotive_job,
)


class FakeProviders:
    """Answers like the four keyless APIs. ``fail`` holds hosts that are down."""

    def __init__(self):
        self.arbeitnow, self.remotive, self.himalayas, self.jobicy = [], [], [], []
        self.fail: set[str] = set()
        self.states: dict[str, str] = {}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host = request.url.host.removeprefix("www.")
        if host in self.fail:
            return httpx.Response(503)
        if host == "remotive.com":
            body = {"jobs": self.remotive}
        elif host == "himalayas.app":
            body = {"jobs": self.himalayas}
        elif host == "jobicy.com" and request.url.path.endswith("/status"):
            ids = request.url.params["ids"].split(",")
            body = {"jobs": [{"id": i, "status": self.states.get(i, "unknown")} for i in ids]}
        elif host == "jobicy.com":
            body = {"jobs": self.jobicy, "hasMore": False}
        else:
            jobs = self.arbeitnow if host == "arbeitnow.com" else []
            body = {"data": jobs, "links": {"next": None}}
        return httpx.Response(200, json=body)


@pytest.fixture
def web() -> FakeProviders:
    return FakeProviders()


@pytest.fixture
def sync(session_factory, settings, web):
    def run(key: str) -> SyncRun | None:
        provider = all_providers(settings)[key]
        return synchronise(session_factory, settings, provider, "manual", None, offline(web))

    return run


def age(db, hours: float) -> None:
    """Pretend that everything stored so far happened earlier."""
    earlier = utcnow() - timedelta(hours=hours)
    db.execute(
        update(JobSource).values(
            last_seen_at=earlier, last_verified_at=earlier, last_checked_at=earlier
        )
    )
    db.commit()


def only_job(db) -> Job:
    db.expire_all()
    return db.scalars(select(Job)).one()


def count(db, *conditions) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(Job).where(*conditions))


class TestIngestion:
    def test_new_listing(self, sync, web, db):
        web.arbeitnow = [arbeitnow_job()]
        run = sync("arbeitnow")
        assert (run.status, run.fetched, run.created) == ("success", 1, 1)
        job = only_job(db)
        assert job.title == "Python Developer"
        assert (job.location, job.country) == ("Berlin, Germany", "Germany")
        assert job.original_application_url == web.arbeitnow[0]["url"]
        assert job.source_published_at.isoformat() == "2026-12-26T12:40:13+00:00"
        assert job.last_verified_at is not None
        assert (job.is_active, job.source_type, job.owner_id) == (True, "JOB_AGGREGATOR", None)

    def test_unchanged_listing_only_refreshes_the_dates(self, sync, web, db):
        web.arbeitnow = [arbeitnow_job()]
        sync("arbeitnow")
        before = only_job(db)
        first_seen, verified, digest = (
            before.first_seen_at, before.last_verified_at, before.content_hash,
        )  # fmt: skip
        run = sync("arbeitnow")
        assert (run.created, run.updated, run.unchanged) == (0, 0, 1)
        after = only_job(db)
        assert after.first_seen_at == first_seen
        assert after.last_verified_at > verified
        assert after.content_hash == digest

    def test_changed_listing_updates_the_same_job(self, sync, web, db):
        web.arbeitnow = [arbeitnow_job()]
        sync("arbeitnow")
        old_id, old_hash = only_job(db).id, only_job(db).content_hash
        web.arbeitnow = [arbeitnow_job(description=f"<p>{LONG_TEXT} Kubernetes is a plus.</p>")]
        assert sync("arbeitnow").updated == 1
        job = only_job(db)
        assert job.id == old_id
        assert job.content_hash != old_hash
        assert "Kubernetes" in [*job.required_skills, *job.preferred_skills]

    def test_invalid_listings_are_counted(self, sync, web, db):
        web.arbeitnow = [arbeitnow_job(), arbeitnow_job("bad", url="javascript:alert(1)"), {}]
        run = sync("arbeitnow")
        assert (run.created, run.invalid) == (1, 2)

    def test_a_failure_keeps_what_was_already_read(self, session_factory, settings, db):
        def respond(request):
            if request.url.params["page"] == "1":
                body = {"data": [arbeitnow_job()], "links": {"next": "more"}}
                return httpx.Response(200, json=body)
            return httpx.Response(500)

        provider = all_providers(settings)["arbeitnow"]
        run = synchronise(session_factory, settings, provider, "manual", None, offline(respond))
        assert (run.status, run.error_kind, run.created) == ("partial", "unavailable", 1)
        assert count(db) == 1

    def test_unexpected_errors_are_logged_without_details(self, sync, web, db, monkeypatch):
        web.arbeitnow = [arbeitnow_job()]

        def crash(*_):
            raise RuntimeError("secret detail")

        monkeypatch.setattr(ingestion, "job_fields", crash)
        run = sync("arbeitnow")
        assert (run.status, run.error_kind) == ("failed", "internal")
        assert "secret" not in run.error
        assert db.get(ProviderState, "arbeitnow").locked_at is None


class TestDeduplication:
    def same_text(self, text=LONG_TEXT):
        return f"<p>{text}</p>"

    def test_the_same_vacancy_at_two_providers_is_one_job(self, sync, web, db):
        web.arbeitnow = [arbeitnow_job(company_name="Nebius GmbH", title="Data Engineer",
                                       location="Europe", remote=True)]  # fmt: skip
        web.jobicy = [jobicy_job(companyName="Nebius", jobTitle="Data Engineer")]
        sync("arbeitnow")
        run = sync("jobicy")
        assert (run.created, run.duplicates) == (0, 1)
        job = only_job(db)
        assert [source.source_name for source in job.sources] == ["Arbeitnow", "Jobicy"]
        assert job.source_name == "Arbeitnow"

    def test_the_same_link_is_the_same_job(self, sync, web, db):
        link = "https://careers.example.com/jobs/1"
        web.arbeitnow = [arbeitnow_job(url=f"{link}?utm_source=arbeitnow")]
        web.remotive = [remotive_job(url=link)]
        sync("arbeitnow")
        assert sync("remotive").duplicates == 1

    @pytest.mark.parametrize(
        "change",
        [
            {"title": "Senior Python Developer"},
            {"company_name": "Another Company"},
            {"location": "Munich"},
            {"description": "<p>Maintain an old warehouse application written in Python 2 and "
             "answer questions of its users by phone and in person every day.</p>"},
        ],
    )  # fmt: skip
    def test_similar_but_different_vacancies_stay_apart(self, sync, web, db, change):
        web.arbeitnow = [arbeitnow_job(), arbeitnow_job("another-slug", **change)]
        run = sync("arbeitnow")
        assert (run.created, run.duplicates) == (2, 0)

    def test_private_jobs_are_never_merged(self, sync, web, db):
        user = User(email="a@b.c", name="A", password_hash="x")
        db.add(user)
        db.flush()
        db.add(
            Job(title="Python Developer", company="Prior Labs", location="Berlin",
                description=LONG_TEXT, category="Software Engineering", source_name="x",
                content_hash="x", dedupe_key="x", owner_id=user.id)
        )  # fmt: skip
        db.commit()
        web.arbeitnow = [arbeitnow_job()]
        assert sync("arbeitnow").created == 1


class TestFreshness:
    def test_complete_feed_closes_missing_jobs(self, sync, web, db):
        web.remotive = [remotive_job(1), remotive_job(2)]
        sync("remotive")
        web.remotive = [remotive_job(1)]
        assert sync("remotive").deactivated == 1
        closed = db.scalars(select(Job).where(Job.is_active.is_(False))).one()
        assert (closed.external_job_id, closed.inactive_reason) == ("2", "closed")

    def test_reopened_job_becomes_active_again(self, sync, web, db):
        web.remotive = [remotive_job(1), remotive_job(2)]
        sync("remotive")
        web.remotive = [remotive_job(1)]
        sync("remotive")
        web.remotive = [remotive_job(1), remotive_job(2)]
        run = sync("remotive")
        assert (run.created, run.updated) == (0, 1)
        assert count(db, Job.is_active.is_(True)) == 2

    @pytest.mark.parametrize("problem", ["down", "empty", "broken", "suspicious"])
    def test_a_provider_problem_never_closes_jobs(self, sync, web, db, problem):
        web.remotive = [remotive_job(n) for n in range(30)]
        sync("remotive")
        age(db, 24 * 60)  # long enough to be stale
        if problem == "down":
            web.fail = {"remotive.com"}
        elif problem == "empty":
            web.remotive = []
        elif problem == "broken":
            web.remotive = [{"id": n} for n in range(30)]
        else:
            web.remotive = web.remotive[:1]
        run = sync("remotive")
        if problem == "suspicious":
            # Not treated as closed at once; the ordinary stale rule still applies.
            closed = Job.inactive_reason == "closed"
            assert count(db, closed) == 0
            return
        assert run.deactivated == 0
        assert count(db, Job.is_active.is_(True)) == 30

    def test_partial_feed_does_not_close_but_goes_stale(self, sync, web, db):
        web.arbeitnow = [arbeitnow_job()]
        sync("arbeitnow")
        web.arbeitnow = [arbeitnow_job("newer", title="Designer")]
        assert sync("arbeitnow").deactivated == 0
        age(db, 24 * 22)
        assert sync("arbeitnow").deactivated == 1
        assert count(db, Job.inactive_reason == "stale") == 1

    def test_expiry_date(self, sync, web, db):
        web.himalayas = [himalayas_job()]
        sync("himalayas")
        assert count(db) == 1
        db.execute(update(JobSource).values(expires_at=utcnow() - timedelta(minutes=1)))
        db.commit()
        web.himalayas = []
        assert sync("remotive").deactivated == 1  # any run applies expiry dates
        assert only_job(db).inactive_reason == "expired"

    def test_already_expired_listings_are_not_imported(self, sync, web, db):
        web.himalayas = [himalayas_job(expiryDate=1600000000)]
        assert sync("himalayas").created == 0

    def test_listings_that_left_the_feed_are_verified(self, sync, web, db):
        web.jobicy = [jobicy_job(1), jobicy_job(2, jobTitle="Data Analyst"),
                      jobicy_job(3, jobTitle="Designer")]  # fmt: skip
        sync("jobicy")
        age(db, 48)
        web.jobicy = [jobicy_job(4, jobTitle="Recruiter")]
        web.states = {"1": "active", "2": "closed"}
        assert sync("jobicy").deactivated == 1
        states = {s.external_id: s for s in db.scalars(select(JobSource))}
        assert states["1"].last_verified_at > utcnow() - timedelta(hours=1)
        assert not states["2"].is_active
        assert states["3"].is_active  # "unknown" proves nothing

    def test_job_stays_open_while_another_source_has_it(self, sync, web, db):
        link = "https://careers.example.com/jobs/1"
        web.remotive = [remotive_job(1, url=link), remotive_job(2)]
        web.arbeitnow = [arbeitnow_job(url=link)]
        sync("remotive")
        sync("arbeitnow")
        web.remotive = [remotive_job(2)]
        assert sync("remotive").deactivated == 0
        job = db.scalars(select(Job).where(Job.original_application_url == link)).one()
        assert (job.is_active, job.source_name) == (True, "Arbeitnow")

    def test_hidden_jobs_are_deleted_after_the_retention_time(self, sync, web, db):
        web.remotive = [remotive_job(1), remotive_job(2)]
        sync("remotive")
        db.execute(
            update(Job)
            .where(Job.external_job_id == "2")
            .values(is_active=False, inactive_since=utcnow() - timedelta(days=31))
        )
        db.commit()
        web.remotive = [remotive_job(1)]
        sync("remotive")
        assert count(db) == 1


class TestSchedule:
    def test_one_failing_provider_does_not_stop_the_others(self, session_factory, settings, web):
        web.arbeitnow, web.jobicy = [arbeitnow_job()], [jobicy_job()]
        web.fail = {"himalayas.app"}
        runs = {r.provider: r for r in run_due(session_factory, settings, offline(web))}
        assert set(runs) == {"himalayas", "arbeitnow", "jobicy", "remotive"}
        assert runs["himalayas"].status == "failed"
        assert runs["arbeitnow"].created == 1
        assert run_due(session_factory, settings, offline(web)) == []  # nothing is due now

    def test_intervals_and_backoff(self, settings):
        provider = all_providers(settings)["arbeitnow"]
        now = utcnow()
        state = ProviderState(provider="arbeitnow", enabled=True, consecutive_failures=0)
        assert is_due(provider, state, now)
        state.last_attempt_at = now
        assert next_due(provider, state) - now == provider.info.sync_interval
        state.consecutive_failures = 1
        assert next_due(provider, state) - now == timedelta(minutes=15)
        state.consecutive_failures = 3
        assert next_due(provider, state) - now == timedelta(minutes=60)
        state.consecutive_failures = 50
        assert next_due(provider, state) - now == provider.info.sync_interval
        state.enabled = False
        assert not is_due(provider, state, now + timedelta(days=9))

    def test_a_provider_runs_only_once_at_a_time(self, sync, web, db):
        provider_state(db, "arbeitnow").locked_at = utcnow()
        db.commit()
        assert sync("arbeitnow") is None
        # A run that was killed releases the provider after a while.
        provider_state(db, "arbeitnow").locked_at = utcnow() - timedelta(hours=1)
        db.commit()
        assert sync("arbeitnow").status == "success"

    def test_daily_budget(self, sync, web, db):
        web.remotive = [remotive_job()]
        for _ in range(4):
            assert sync("remotive").status == "success"
        assert sync("remotive") is None

    def test_disabled_and_unconfigured_providers_do_not_run(self, sync, db):
        provider_state(db, "arbeitnow").enabled = False
        db.commit()
        assert sync("arbeitnow") is None
        assert sync("adzuna") is None
