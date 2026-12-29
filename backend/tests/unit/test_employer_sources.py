"""Reading the job boards that employers publish, without a network."""

import httpx
import pytest

from app.jobs.normalization import job_fields
from app.jobs.providers import all_providers
from app.jobs.providers.ats import Board, source_type_of
from tests.employer_payloads import (
    LISTINGS,
    ashby_job,
    envelope,
    greenhouse_job,
    lever_job,
    smartrecruiters_job,
    workable_job,
)
from tests.provider_payloads import client_for, settings_with

BOARD = Board("acme", "Acme", "https://careers.acme.example")
every_system = pytest.mark.parametrize("key", list(LISTINGS))


def respond_with(key, jobs):
    def respond(request: httpx.Request) -> httpx.Response:
        if key == "smartrecruiters" and not request.url.path.endswith("/postings"):
            identifier = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=next(j for j in jobs if j["id"] == identifier))
        return httpx.Response(200, json=envelope(key, jobs))

    return respond


def read(key, handler, boards=(BOARD,)):
    settings = settings_with()
    provider = all_providers(settings)[key]
    provider.boards = list(boards)
    with client_for(settings, handler) as client:
        return list(provider.fetch(client))


def one(key, raw):
    [page] = read(key, respond_with(key, [raw]))
    [job] = page.jobs
    return job


@every_system
class TestEverySystem:
    def test_listing(self, key):
        raw = LISTINGS[key]()
        [page] = read(key, respond_with(key, [raw]))
        assert (page.board, page.board_complete, page.published) == ("acme", True, 1)
        [job] = page.jobs
        assert (job.company, job.ats_provider, job.board) == ("Acme", key, "acme")
        assert job.careers_url == "https://careers.acme.example"
        assert job.external_id.startswith("acme:")
        assert job.published_at is not None
        assert "Python" in job.description and "<" not in job.description
        # Links are copied from the response and never put together.
        assert job.application_url in raw.values() and job.source_url in raw.values()
        assert job.source_type == "ATS_EMPLOYER"
        stored = job_fields(job, "Test")
        assert stored["india_eligible"] is True
        assert stored["country"] == "India"
        assert stored["cities"]

    def test_unknown_board(self, key):
        def respond(_):
            if key == "smartrecruiters":  # does not say that a company is unknown
                return httpx.Response(200, json=envelope(key, []))
            return httpx.Response(404)

        [page] = read(key, respond)
        if key == "smartrecruiters":
            assert page.published == 0
        else:
            assert page.board_error.kind == "not_found"

    def test_timeout_affects_only_one_board(self, key):
        good = respond_with(key, [LISTINGS[key]()])

        def respond(request):
            if "/broken" in request.url.path:
                raise httpx.ReadTimeout("slow", request=request)
            return good(request)

        broken = Board("broken", "Broken", "https://broken.example")
        first, second = read(key, respond, [broken, BOARD])
        assert (first.board, first.board_error is not None) == ("broken", True)
        assert not first.board_complete
        assert (second.board, len(second.jobs)) == ("acme", 1)

    def test_malformed_response_is_an_error_and_not_an_empty_board(self, key):
        [page] = read(key, lambda _: httpx.Response(200, json={"message": "maintenance"}))
        assert page.board_error.kind == "invalid_response"
        assert not page.board_complete

    def test_listing_with_missing_fields_is_counted_and_skipped(self, key):
        good = LISTINGS[key]()
        title = {"lever": "text", "lever_eu": "text", "smartrecruiters": "name"}.get(key, "title")
        bad = {**good, "id": "x", title: None}
        [page] = read(key, respond_with(key, [bad, good]))
        assert (len(page.jobs), page.invalid) == (1, 1)


class TestRelevance:
    """Only jobs in the configured country, or remote ones that name no other."""

    def titles(self, key, *jobs):
        [page] = read(key, respond_with(key, list(jobs)))
        assert page.published == len(jobs)
        return [job.title for job in page.jobs]

    def test_greenhouse(self):
        kept = self.titles(
            "greenhouse",
            greenhouse_job(1, title="Office"),
            greenhouse_job(2, title="Foreign office", location={"name": "Berlin, Germany"}),
            greenhouse_job(3, title="Remote", location={"name": "Remote"}),
            greenhouse_job(4, title="Remote US", location={"name": "Remote - USA"}),
            greenhouse_job(5, title="Two", location={"name": "London, UK; Pune, India"}),
            greenhouse_job(6, title="Unknown office", location={"name": "Headquarters"}),
        )
        assert kept == ["Office", "Remote", "Two"]

    def test_unlisted_ashby_jobs_are_ignored(self):
        [page] = read("ashby", respond_with("ashby", [ashby_job(isListed=False), ashby_job("x")]))
        assert [job.external_id for job in page.jobs] == ["acme:x"]
        assert page.published == 1


def test_details():
    job = one("lever", lever_job())
    assert (job.employment_type, job.remote_status) == ("internship", "hybrid")
    assert job.department == "Data / Analytics"
    assert "What you do\n- Write SQL" in job.description
    assert one("lever", lever_job(applyUrl=None)).application_url.endswith("/a1b2")
    assert one("ashby", ashby_job()).remote_status == "onsite"
    assert one("ashby", ashby_job(workplaceType="Hybrid", isRemote=True)).remote_status == "hybrid"
    assert one("smartrecruiters", smartrecruiters_job()).experience_level == "entry"
    assert one("workable", workable_job()).location == "Noida, Uttar Pradesh, India"
    updated = one("greenhouse", greenhouse_job(first_published=None))
    assert updated.date_is_update


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://careers.acme.example/jobs/1", "DIRECT_EMPLOYER"),
        ("https://job-boards.eu.greenhouse.io/acme/jobs/1", "ATS_EMPLOYER"),
        ("https://jobs.lever.co/acme/1", "ATS_EMPLOYER"),
        ("https://greenhouse.io.example.com/jobs/1", "DIRECT_EMPLOYER"),
    ],
)
def test_source_type(url, expected):
    assert source_type_of(url) == expected
    raw = greenhouse_job(absolute_url=url)
    assert one("greenhouse", raw).source_type == expected


def test_unsafe_links_are_rejected():
    [page] = read(
        "greenhouse",
        respond_with("greenhouse", [greenhouse_job(absolute_url="javascript:alert(1)")]),
    )
    assert (page.jobs, page.invalid) == ([], 1)


def test_smartrecruiters_reads_known_listings_only_once():
    settings = settings_with()
    provider = all_providers(settings)["smartrecruiters"]
    provider.boards = [BOARD]
    old = smartrecruiters_job("1")
    changed = smartrecruiters_job("2")
    jobs = [old, changed, smartrecruiters_job("3")]
    read_once = one("smartrecruiters", old)
    provider.known = {"acme:1": read_once.published_at, "acme:2": None}
    paths = []

    def respond(request):
        paths.append(request.url.path)
        return respond_with("smartrecruiters", jobs)(request)

    with client_for(settings, respond) as client:
        [page] = provider.fetch(client)
    assert [job.external_id for job in page.jobs] == ["acme:2", "acme:3"]
    assert page.still_open == ["acme:1", "acme:2"]
    assert not any(path.endswith("/1") for path in paths)
