import json
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import ValidationError

from app.jobs.providers import all_providers
from app.jobs.providers.ats import AtsProvider
from app.jobs.providers.base import ProviderClient, ProviderError
from app.jobs.schemas import ProviderQuery, safe_external_url
from tests.provider_payloads import (
    adzuna_job,
    arbeitnow_job,
    client_for,
    himalayas_job,
    jobicy_job,
    jooble_job,
    remotive_job,
    settings_with,
)

CREDENTIALS = {
    "adzuna_app_id": "test-id",
    "adzuna_app_key": "test-secret-key",
    "jooble_api_key": "test-jooble-key",
}
# Provider key -> the response that holds the given listings.
ENVELOPES = {
    "arbeitnow": lambda jobs: {"data": jobs, "links": {"next": None}},
    "remotive": lambda jobs: {"jobs": jobs},
    "himalayas": lambda jobs: {"jobs": jobs},
    "jobicy": lambda jobs: {"jobs": jobs, "hasMore": False},
    "adzuna": lambda jobs: {"results": jobs},
    "jooble": lambda jobs: {"totalCount": len(jobs), "jobs": jobs},
}
LISTINGS = {
    "arbeitnow": arbeitnow_job,
    "remotive": remotive_job,
    "himalayas": himalayas_job,
    "jobicy": jobicy_job,
    "adzuna": adzuna_job,
    "jooble": jooble_job,
}
every_provider = pytest.mark.parametrize("key", list(ENVELOPES))


def fetch(key, handler, **options):
    settings = settings_with(**CREDENTIALS, **options)
    with client_for(settings, handler) as client:
        return list(all_providers(settings)[key].fetch(client)), client


def first(key, raw):
    pages, _ = fetch(key, lambda _: httpx.Response(200, json=ENVELOPES[key]([raw])))
    return pages[0].jobs[0]


def test_envelopes_cover_all_providers():
    providers = all_providers(settings_with())
    boards = {key for key, item in providers.items() if isinstance(item, AtsProvider)}
    assert set(ENVELOPES) == set(providers) - boards  # those have their own tests


@every_provider
class TestEveryProvider:
    def test_success(self, key):
        job = first(key, LISTINGS[key]())
        assert job.title and job.company and job.external_id
        assert job.application_url.startswith("https://")
        assert "<" not in job.description
        assert job.published_at.tzinfo is not None

    def test_empty_response(self, key):
        pages, _ = fetch(key, lambda _: httpx.Response(200, json=ENVELOPES[key]([])))
        assert not any(page.jobs or page.invalid for page in pages)

    @pytest.mark.parametrize("body", ["[]", "null", '{"unexpected": 1}', "<html>blocked</html>"])
    def test_unexpected_structure(self, key, body):
        with pytest.raises(ProviderError) as error:
            fetch(key, lambda _: httpx.Response(200, text=body))
        assert error.value.kind == "invalid_response"

    def test_malformed_listings_are_skipped(self, key):
        good = LISTINGS[key]()
        broken = [{}, None, "text", {**good, **dict.fromkeys(good)}]
        pages, _ = fetch(key, lambda _: httpx.Response(200, json=ENVELOPES[key]([*broken, good])))
        assert len(pages[0].jobs) == 1

    def test_timeout_is_retried_and_reported(self, key):
        def slow(request):
            raise httpx.ReadTimeout("slow", request=request)

        with pytest.raises(ProviderError) as error:
            fetch(key, slow)
        assert error.value.kind == "timeout"

    def test_rate_limit(self, key):
        with pytest.raises(ProviderError) as error:
            fetch(key, lambda _: httpx.Response(429))
        assert error.value.kind == "rate_limited"

    @pytest.mark.parametrize("status", [401, 403])
    def test_refused_access_is_not_retried(self, key, status):
        calls = []

        def refuse(request):
            calls.append(request)
            return httpx.Response(status)

        with pytest.raises(ProviderError) as error:
            fetch(key, refuse)
        assert error.value.kind == "auth"
        assert len(calls) == 1

    def test_errors_never_contain_the_address_or_credentials(self, key):
        def fail(request):
            raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

        with pytest.raises(ProviderError) as error:
            fetch(key, fail)
        text = str(error.value)
        assert "http" not in text.lower().replace("httperror", "")
        assert not any(secret in text for secret in CREDENTIALS.values())


class TestClient:
    def request(self, responses, **options):
        waits = []
        remaining = iter(responses)
        client = ProviderClient(
            settings_with(**options),
            transport=httpx.MockTransport(lambda _: next(remaining)),
            sleep=waits.append,
        )
        with client:
            return client.get("https://api.example.com"), waits, client.requests

    def test_retries_with_growing_pauses(self):
        ok = httpx.Response(200, json={"ok": True})
        body, waits, requests = self.request([httpx.Response(500), httpx.Response(503), ok])
        assert body == {"ok": True}
        assert requests == 3
        assert 1 <= waits[0] <= 2 <= waits[1] <= 3

    def test_respects_retry_after(self):
        limited = httpx.Response(429, headers={"Retry-After": "17"})
        _, waits, _ = self.request([limited, httpx.Response(200, json={})])
        assert waits == [17]

    def test_does_not_wait_for_hours(self):
        limited = httpx.Response(429, headers={"Retry-After": "7200"})
        with pytest.raises(ProviderError):
            self.request([limited])

    def test_pauses_between_requests(self):
        waits = []
        client = ProviderClient(
            settings_with(),
            request_interval=5,
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json={})),
            sleep=waits.append,
        )
        with client:
            client.get("https://api.example.com")
            client.get("https://api.example.com")
        assert len(waits) == 1 and 4 < waits[0] <= 5


class TestPagination:
    def test_arbeitnow_reads_until_the_last_page_of_both_feeds(self):
        requested = []

        def respond(request):
            page = int(request.url.params["page"])
            requested.append((request.url.host, page))
            job = arbeitnow_job(f"{request.url.host}-{page}")
            following = "https://next" if page < 2 else None
            return httpx.Response(200, json={"data": [job], "links": {"next": following}})

        pages, _ = fetch("arbeitnow", respond)
        assert [page.jobs[0].external_id for page in pages] == [
            "www.arbeitnow.com-1", "www.arbeitnow.com-2",
            "www.arbeitnow.co.uk-1", "www.arbeitnow.co.uk-2",
        ]  # fmt: skip

    def test_page_limit(self):
        def respond(_):
            return httpx.Response(200, json={"data": [arbeitnow_job()], "links": {"next": "x"}})

        assert len(fetch("arbeitnow", respond, job_sync_max_pages=2)[0]) == 4

    def test_jobicy_follows_the_cursor(self):
        cursors = []

        def respond(request):
            cursors.append(request.url.params.get("cursor"))
            more = len(cursors) == 1
            body = {"jobs": [jobicy_job(len(cursors))], "hasMore": more, "nextCursor": "abc"}
            return httpx.Response(200, json=body)

        pages, _ = fetch("jobicy", respond)
        assert cursors == [None, "abc"]
        assert len(pages) == 2

    def test_himalayas_stops_after_a_short_page_and_hides_micro_tasks(self):
        requests = []

        def respond(request):
            requests.append(dict(request.url.params))
            return httpx.Response(200, json={"jobs": [himalayas_job()] * 3})

        fetch("himalayas", respond)
        assert len(requests) == 3  # interns in India, one profession in India and worldwide
        assert all(params["ai_training"] == "hide" for params in requests)


class TestFields:
    def test_arbeitnow(self):
        job = first("arbeitnow", arbeitnow_job(job_types=["Unbefristeter arbeitsvertrag"]))
        assert job.remote_status is None  # "remote": false does not rule out hybrid work
        assert job.employment_type is None  # a permanent contract can be part-time
        assert job.published_at == datetime(2026, 12, 26, 12, 40, 13, tzinfo=UTC)
        assert first("arbeitnow", arbeitnow_job(remote=True)).remote_status == "remote"
        assert first("arbeitnow", arbeitnow_job(location="")).location is None

    def test_remotive_keeps_the_salary_text(self):
        job = first("remotive", remotive_job())
        assert job.salary_text == "$75k - $95k"
        assert (job.salary_min, job.salary_currency) == (None, None)  # the $ is ambiguous
        assert first("remotive", remotive_job(salary="")).salary_text is None

    def test_himalayas(self):
        job = first("himalayas", himalayas_job(minSalary=400, maxSalary=500, currency="EUR"))
        assert (job.salary_min, job.salary_max, job.salary_period) == (400, 500, "year")
        assert job.application_url.endswith("?utm_source=api")  # must stay unchanged
        assert job.countries == ["India"]
        assert job.date_is_update
        anywhere = first("himalayas", himalayas_job(locationRestrictions=[]))
        assert anywhere.location == "Worldwide"
        intern = first("himalayas", himalayas_job(employmentType="Intern"))
        assert (intern.employment_type, intern.experience_level) == ("internship", "intern")

    def test_jobicy(self):
        job = first("jobicy", jobicy_job())
        assert job.title == "Senior Software Engineer (AI & Tooling)"
        assert job.experience_level == "senior"
        assert first("jobicy", jobicy_job(jobLevel="Any")).experience_level is None

    def test_adzuna_drops_estimated_salaries(self):
        job = first("adzuna", adzuna_job())
        assert (job.salary_min, job.salary_currency) == (900000, "INR")
        assert job.title == "Python Developer"
        assert job.description_is_excerpt
        estimated = first("adzuna", adzuna_job(salary_is_predicted="1"))
        assert (estimated.salary_min, estimated.salary_currency) == (None, None)

    def test_jooble(self):
        job = first("jooble", jooble_job())
        assert job.external_id == "in.jooble.org:77"
        assert job.salary_text == "17,600 INR"
        assert job.published_at == datetime(2026, 12, 15, 12, 55, 35, 387000, tzinfo=UTC)


class TestCredentials:
    def test_missing_credentials_leave_a_provider_unconfigured(self):
        providers = all_providers(settings_with())
        unconfigured = {key for key, provider in providers.items() if not provider.configured}
        assert unconfigured == {"adzuna", "jooble"}
        assert all(p.configured for p in all_providers(settings_with(**CREDENTIALS)).values())

    def test_requests_follow_the_documentation(self):
        seen = []

        def respond(request):
            seen.append(request)
            return httpx.Response(200, json={"results": [], "jobs": []})

        fetch("adzuna", respond)
        fetch("jooble", respond)
        adzuna, jooble = seen
        assert adzuna.url.path == "/v1/api/jobs/in/search/1"
        assert adzuna.url.params["app_id"] == "test-id"
        assert (jooble.method, jooble.url.host) == ("POST", "in.jooble.org")
        assert jooble.url.path == "/api/test-jooble-key"
        assert json.loads(jooble.content)["location"] == "India"

    @pytest.mark.parametrize("domain", ["evil.com", "jooble.org.evil.com", "in.jooble.org/x"])
    def test_the_jooble_key_only_goes_to_jooble(self, domain):
        with pytest.raises(ValidationError):
            settings_with(jooble_domain=domain)


def test_live_search_parameters():
    settings = settings_with(**CREDENTIALS)
    query = ProviderQuery(keywords="data analyst", country="IN", city="Bengaluru", internship=True)
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(200, json={"results": [], "jobs": []})

    for key in ("himalayas", "adzuna", "jooble"):
        with client_for(settings, respond) as client:
            list(all_providers(settings)[key].search(client, query))
    himalayas, adzuna, jooble = seen
    assert himalayas.url.params["employment_type"] == "Intern"
    assert himalayas.url.params["country"] == "IN"
    assert adzuna.url.params["where"] == "Bengaluru"
    assert json.loads(jooble.content)["keywords"] == "data analyst intern"


def test_status_checks():
    settings = settings_with()
    paths = {"/open": 200, "/closed": 410, "/gone": 404}

    def himalayas(request):
        status = next(code for path, code in paths.items() if request.url.path.endswith(path))
        return httpx.Response(status, json={})

    with client_for(settings, himalayas) as client:
        states = all_providers(settings)["himalayas"].check(client, list(paths))
    assert states == {"/open": "active", "/closed": "closed", "/gone": "unknown"}

    def jobicy(request):
        assert request.url.params["ids"] == "1,2,3"
        entries = [{"id": 1, "status": "active"}, {"id": 2, "status": "closed"},
                   {"id": 3, "status": "unknown"}]  # fmt: skip
        return httpx.Response(200, json={"jobs": entries})

    with client_for(settings, jobicy) as client:
        states = all_providers(settings)["jobicy"].check(client, ["1", "2", "3"])
    assert states == {"1": "active", "2": "closed", "3": "unknown"}


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)", "data:text/html,x", "ftp://example.com/x", "//example.com",
        "https://user:pw@example.com", "http://localhost/admin", "http://127.0.0.1:8000",
        "http://10.0.0.5/x", "http://169.254.169.254/latest", "http://[::1]/",
        "http://db.internal/", "https://intranet/x", "https://example.com/a b", "",
        "https://example.com\\@evil.com",
    ],
)  # fmt: skip
def test_unsafe_links_are_rejected(url):
    with pytest.raises(ValueError):
        safe_external_url(url)


def test_a_safe_link_is_not_changed():
    url = "https://example.com/Jobs/1?b=2&a=1&utm_source=api#apply"
    assert safe_external_url(url) == url
