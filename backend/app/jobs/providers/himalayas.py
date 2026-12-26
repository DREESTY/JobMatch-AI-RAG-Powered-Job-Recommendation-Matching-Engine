"""Himalayas remote jobs API: https://himalayas.app/api"""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from app.jobs.preprocessing import html_to_text
from app.jobs.providers.base import (
    JobProvider,
    ListingStatus,
    Page,
    ProviderClient,
    ProviderInfo,
    field_of,
    first_known,
    from_timestamp,
)
from app.jobs.schemas import ProviderJob, ProviderQuery, SalaryPeriod
from app.utils.levels import EmploymentType, ExperienceLevel
from app.utils.places import WORLDWIDE

_URL = "https://himalayas.app/jobs/api"
_PAGE_SIZE = 20
_TYPES: dict[str, EmploymentType] = {
    "full time": "full_time", "part time": "part_time", "contractor": "contract",
    "temporary": "temporary", "intern": "internship",
}  # fmt: skip
_LEVELS: dict[str, ExperienceLevel] = {
    "entry level": "entry", "mid level": "mid", "senior": "senior", "manager": "lead",
    "director": "lead", "executive": "lead",
}  # fmt: skip
_PERIODS: dict[str, SalaryPeriod] = {
    "hourly": "hour", "weekly": "week", "monthly": "month", "annual": "year",
}  # fmt: skip


class HimalayasProvider(JobProvider):
    info = ProviderInfo(
        key="himalayas",
        name="Himalayas",
        homepage="https://himalayas.app",
        documentation="https://himalayas.app/api",
        coverage="Remote jobs worldwide, including many that are open to candidates in India",
        terms="Name and link Himalayas, apply through the supplied link, remove expired jobs, "
        "no forwarding to other job sites.",
        sync_interval=timedelta(hours=6),
        request_interval=1.5,
        supports_search=True,
    )

    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        # The full feed holds over 100,000 jobs, so only the configured markets and
        # professions are read, newest first.
        pages = self.settings.job_sync_max_pages
        for country in self.settings.job_sync_countries:
            yield from self._search(
                client, {"country": country, "employment_type": "Intern"}, pages
            )
            for words in self.settings.job_sync_queries:
                yield from self._search(client, {"country": country, "q": words}, 2)
        for words in self.settings.job_sync_queries:
            yield from self._search(client, {"worldwide": "true", "q": words}, 1)

    def search(self, client: ProviderClient, query: ProviderQuery) -> Iterator[Page]:
        params = {"q": query.keywords}
        if query.country:
            params["country"] = query.country
        if query.internship:
            params["employment_type"] = "Intern"
        if query.entry_level:
            params["seniority"] = "Entry-level"
        yield from self._search(client, params, 2, sort="relevant")

    def _search(
        self, client: ProviderClient, params: dict[str, str], pages: int, sort: str = "recent"
    ) -> Iterator[Page]:
        # Paid micro-tasks for training AI models are not vacancies.
        params = {**params, "sort": sort, "ai_training": "hide"}
        for number in range(1, pages + 1):
            listings = field_of(client.get(f"{_URL}/search", {**params, "page": number}), "jobs")
            yield self.page(listings)
            if len(listings) < _PAGE_SIZE:
                break

    def check(self, client: ProviderClient, external_ids: list[str]) -> dict[str, ListingStatus]:
        result: dict[str, ListingStatus] = {}
        for external_id in external_ids:
            answer = client.request("GET", f"{_URL}{external_id}", accept=(404, 410))
            if answer == 410:
                result[external_id] = "closed"
            else:
                # 404 means "not available through the API", which does not prove a closure.
                result[external_id] = "unknown" if answer == 404 else "active"
        return result

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        path = urlsplit(raw["guid"]).path
        if not path.startswith("/companies/") or ".." in path:
            raise ValueError("unexpected listing address")
        # Several levels mean "from the first one upwards".
        levels = [level for level in _LEVELS if level in _labels(raw.get("seniority"))]
        restrictions = [str(country) for country in raw.get("locationRestrictions") or []]
        low, high = raw.get("minSalary") or None, raw.get("maxSalary") or None
        period = _PERIODS.get(raw.get("salaryPeriod") or "")
        has_salary = bool((low or high) and raw.get("currency") and period)
        kind = first_known([raw.get("employmentType") or ""], _TYPES)
        return ProviderJob(
            external_id=path,
            title=raw["title"][:200],
            company=raw["companyName"][:200],
            description=html_to_text(raw["description"])[:30000],
            application_url=raw["applicationLink"],
            source_url=raw["guid"],
            # An empty list is documented as "open to candidates anywhere".
            location=None if restrictions else WORLDWIDE,
            countries=restrictions,
            remote_status="remote",  # the board only accepts remote jobs
            employment_type=kind,
            experience_level="intern"
            if kind == "internship"
            else (_LEVELS[levels[0]] if levels else None),
            category_hint=" ".join(raw.get("parentCategories") or []),
            salary_min=low if has_salary else None,
            salary_max=high if has_salary else None,
            salary_currency=raw["currency"] if has_salary else None,
            salary_period=period if has_salary else None,
            published_at=from_timestamp(raw.get("pubDate")),
            date_is_update=True,
            expires_at=from_timestamp(raw.get("expiryDate")),
        )


def _labels(values: list[str] | None) -> set[str]:
    return {value.lower().replace("-", " ") for value in values or []}
