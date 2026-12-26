"""Arbeitnow job board API: https://www.arbeitnow.com/blog/job-board-api"""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

from app.jobs.preprocessing import html_to_text
from app.jobs.providers.base import (
    JobProvider,
    Page,
    ProviderClient,
    ProviderInfo,
    field_of,
    first_known,
    from_timestamp,
    text_or_none,
)
from app.jobs.schemas import ProviderJob
from app.utils.levels import EmploymentType, ExperienceLevel, detect_remote_status

# The second feed covers the United Kingdom and has the same format.
_FEEDS = (
    "https://www.arbeitnow.com/api/job-board-api",
    "https://www.arbeitnow.co.uk/api/job-board-api",
)
# Labels are free text in several languages. Contract length says nothing about hours,
# so "permanent" and "unbefristet" are not translated.
_TYPES: dict[str, EmploymentType] = {
    "full time": "full_time", "fulltime": "full_time", "fulltime permanent": "full_time",
    "fulltime fixed term": "full_time", "employee / full time": "full_time",
    "vollzeit": "full_time", "part time": "part_time", "parttime": "part_time",
    "parttime permanent": "part_time", "parttime fixed term": "part_time",
    "teilzeit": "part_time", "internship": "internship", "intern": "internship",
    "praktikum": "internship", "contract": "contract", "freelance": "contract",
    "temporary": "temporary",
}  # fmt: skip
_LEVELS: dict[str, ExperienceLevel] = {
    "internship": "intern", "intern": "intern", "entry": "entry", "berufseinstieg": "entry",
    "mid": "mid", "senior": "senior", "manager": "lead", "teamleitung": "lead",
    "executive": "lead", "senior executive": "lead",
}  # fmt: skip


class ArbeitnowProvider(JobProvider):
    info = ProviderInfo(
        key="arbeitnow",
        name="Arbeitnow",
        homepage="https://www.arbeitnow.com",
        documentation="https://www.arbeitnow.com/blog/job-board-api",
        coverage="Mostly Europe: Germany, the UK, France, Switzerland and the Netherlands",
        terms="Free public API. Links back to Arbeitnow; commercial use needs an agreement.",
        sync_interval=timedelta(hours=6),
        request_interval=2,
    )

    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        for url in _FEEDS:
            for number in range(1, self.settings.job_sync_max_pages + 1):
                payload = client.get(url, {"page": number})
                listings = field_of(payload, "data")
                yield self.page(listings)
                if not listings or not (payload.get("links") or {}).get("next"):
                    break

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        labels = [str(label) for label in raw.get("job_types") or []]
        location = text_or_none(raw.get("location"))
        return ProviderJob(
            external_id=raw["slug"],
            title=raw["title"][:200],
            company=raw["company_name"][:200],
            description=html_to_text(raw["description"])[:30000],
            application_url=raw["url"],
            source_url=raw["url"],
            location=location,
            # The flag is only reliable when set: hybrid jobs also have remote = false.
            remote_status="remote"
            if raw.get("remote") is True
            else detect_remote_status(f"{raw['title']} {location or ''}"),
            employment_type=first_known(labels, _TYPES),
            experience_level=first_known(labels, _LEVELS),
            category_hint=" ".join(str(tag) for tag in raw.get("tags") or []),
            published_at=from_timestamp(raw.get("created_at")),
        )
