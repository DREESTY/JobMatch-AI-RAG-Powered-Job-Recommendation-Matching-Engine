"""Jobicy remote jobs API: https://jobicy.com/jobs-rss-feed"""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

from app.jobs.preprocessing import html_to_text
from app.jobs.providers.base import (
    JobProvider,
    ListingStatus,
    Page,
    ProviderClient,
    ProviderInfo,
    field_of,
    first_known,
    from_iso,
    text_or_none,
)
from app.jobs.schemas import ProviderJob, SalaryPeriod
from app.utils.levels import EmploymentType, ExperienceLevel

_URL = "https://jobicy.com/api/jobs"
_TYPES: dict[str, EmploymentType] = {
    "full time": "full_time", "part time": "part_time", "contract": "contract",
    "freelance": "contract", "internship": "internship", "temporary": "temporary",
}  # fmt: skip
_LEVELS: dict[str, ExperienceLevel] = {
    "entry level": "entry", "junior": "entry", "midweight": "mid", "senior": "senior",
    "manager": "lead", "director": "lead", "executive": "lead",
}  # fmt: skip
_PERIODS: dict[str, SalaryPeriod] = {
    "hourly": "hour", "daily": "day", "weekly": "week", "monthly": "month", "yearly": "year",
}  # fmt: skip


class JobicyProvider(JobProvider):
    info = ProviderInfo(
        key="jobicy",
        name="Jobicy",
        homepage="https://jobicy.com",
        documentation="https://jobicy.com/jobs-rss-feed",
        coverage="Remote jobs worldwide from the last seven days",
        terms="Name and link Jobicy, apply through the supplied link.",
        sync_interval=timedelta(hours=6),
        request_interval=1,
    )

    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        params: dict[str, Any] = {"count": 100}
        for _ in range(self.settings.job_sync_max_pages):
            payload = client.get(_URL, params)
            yield self.page(field_of(payload, "jobs"))
            if not payload.get("hasMore") or not payload.get("nextCursor"):
                break
            params["cursor"] = payload["nextCursor"]

    def check(self, client: ProviderClient, external_ids: list[str]) -> dict[str, ListingStatus]:
        payload = client.get(f"{_URL}/status", {"ids": ",".join(external_ids)})
        states: dict[str, ListingStatus] = {"active": "active", "closed": "closed"}
        return {
            str(entry["id"]): states.get(entry.get("status"), "unknown")
            for entry in field_of(payload, "jobs")
        }

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        low, high = raw.get("salaryMin") or None, raw.get("salaryMax") or None
        period = _PERIODS.get(raw.get("salaryPeriod") or "")
        currency = raw.get("salaryCurrency")
        has_salary = bool((low or high) and currency and period)
        return ProviderJob(
            external_id=str(raw["id"]),
            title=html_to_text(raw["jobTitle"])[:200],
            company=html_to_text(raw["companyName"])[:200],
            description=html_to_text(raw["jobDescription"])[:30000],
            application_url=raw["url"],
            source_url=raw["url"],
            location=text_or_none(raw.get("jobGeo")),
            remote_status="remote",  # the board only accepts remote jobs
            employment_type=first_known(raw.get("jobType") or [], _TYPES),
            experience_level=first_known((raw.get("jobLevel") or "").split(","), _LEVELS),
            category_hint=" ".join(html_to_text(i) for i in raw.get("jobIndustry") or []),
            salary_min=low if has_salary else None,
            salary_max=high if has_salary else None,
            salary_currency=currency if has_salary else None,
            salary_period=period if has_salary else None,
            published_at=from_iso(raw.get("pubDate")),
            expires_at=from_iso(raw.get("expiryDate")),
        )
