"""Jooble REST API, documented in the Jooble help center.

Written against the published documentation. It needs a key, and each key is valid for
one regional domain, for example in.jooble.org for India.
"""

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
    from_iso,
    text_or_none,
)
from app.jobs.schemas import ProviderJob, ProviderQuery
from app.utils.levels import detect_employment_type, detect_remote_status


class JoobleProvider(JobProvider):
    info = ProviderInfo(
        key="jooble",
        name="Jooble",
        homepage="https://jooble.org",
        documentation="https://jooblehelpcenter.freshdesk.com/en/support/solutions/articles/"
        "60001448238-rest-api-documentation",
        coverage="The country of the configured regional domain",
        terms="100 free requests a day for each key and country.",
        sync_interval=timedelta(hours=12),
        request_interval=1.5,
        credentials=("JOOBLE_API_KEY",),
        supports_search=True,
        daily_requests=90,
    )

    @property
    def configured(self) -> bool:
        return self.settings.jooble_api_key is not None

    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        for words in self.settings.job_sync_queries:
            yield self._query(client, words, self.settings.jooble_location)

    def search(self, client: ProviderClient, query: ProviderQuery) -> Iterator[Page]:
        words = f"{query.keywords} {'intern' if query.internship else ''}".strip()
        yield self._query(client, words, query.city or self.settings.jooble_location)

    def _query(self, client: ProviderClient, keywords: str, location: str) -> Page:
        key = self.settings.jooble_api_key
        assert key
        payload = client.post(
            f"https://{self.settings.jooble_domain}/api/{key.get_secret_value()}",
            {"keywords": keywords, "location": location, "page": "1"},
        )
        return self.page(field_of(payload, "jobs"))

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        title = html_to_text(raw["title"])
        return ProviderJob(
            external_id=f"{self.settings.jooble_domain}:{raw['id']}",
            title=title[:200],
            company=raw["company"][:200],
            description=html_to_text(raw["snippet"])[:30000],
            description_is_excerpt=True,
            application_url=raw["link"],
            source_url=raw["link"],
            location=text_or_none(raw.get("location")),
            remote_status=detect_remote_status(f"{title} {raw.get('location') or ''}"),
            employment_type=detect_employment_type(raw.get("type") or ""),
            salary_text=(text_or_none(raw.get("salary")) or "")[:200] or None,
            published_at=from_iso(raw.get("updated")),
            date_is_update=True,
        )
