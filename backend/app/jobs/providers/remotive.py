"""Remotive public API: https://remotive.com/api-documentation"""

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
    from_iso,
    text_or_none,
)
from app.jobs.schemas import ProviderJob
from app.utils.levels import EmploymentType

_URL = "https://remotive.com/api/remote-jobs"
_TYPES: dict[str, EmploymentType] = {
    "full time": "full_time", "part time": "part_time", "contract": "contract",
    "freelance": "contract", "internship": "internship",
}  # fmt: skip


class RemotiveProvider(JobProvider):
    info = ProviderInfo(
        key="remotive",
        name="Remotive",
        homepage="https://remotive.com",
        documentation="https://remotive.com/api-documentation",
        coverage="Remote jobs worldwide; many are limited to the USA. Published 24 hours late",
        terms="Name and link Remotive, at most 4 requests a day, no sign-up wall before a "
        "listing, no forwarding to other job sites.",
        sync_interval=timedelta(hours=8),
        request_interval=35,
        complete_feed=True,
        daily_requests=4,
    )

    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        yield self.page(field_of(client.get(_URL), "jobs"))

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        return ProviderJob(
            external_id=str(raw["id"]),
            title=raw["title"][:200],
            company=raw["company_name"][:200],
            description=html_to_text(raw["description"])[:30000],
            application_url=raw["url"],
            source_url=raw["url"],
            location=text_or_none(raw.get("candidate_required_location")),
            remote_status="remote",  # the board only accepts remote jobs
            employment_type=first_known([raw.get("job_type") or ""], _TYPES),
            category_hint=raw.get("category") or "",
            salary_text=(text_or_none(raw.get("salary")) or "")[:200] or None,
            published_at=from_iso(raw.get("publication_date")),
        )
