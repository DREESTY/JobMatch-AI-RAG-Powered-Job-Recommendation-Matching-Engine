"""Adzuna search API: https://developer.adzuna.com/docs/search

Written against the published documentation. It needs an application id and key.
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
from app.utils.levels import detect_remote_status

_URL = "https://api.adzuna.com/v1/api/jobs"
# Countries with an Adzuna index, and the currency of their salaries.
_CURRENCIES = {
    "AT": "EUR", "AU": "AUD", "BE": "EUR", "BR": "BRL", "CA": "CAD", "CH": "CHF", "DE": "EUR",
    "ES": "EUR", "FR": "EUR", "GB": "GBP", "IN": "INR", "IT": "EUR", "MX": "MXN", "NL": "EUR",
    "NZ": "NZD", "PL": "PLN", "SG": "SGD", "US": "USD", "ZA": "ZAR",
}  # fmt: skip


class AdzunaProvider(JobProvider):
    info = ProviderInfo(
        key="adzuna",
        name="Adzuna",
        homepage="https://www.adzuna.com",
        documentation="https://developer.adzuna.com/docs/search",
        coverage="19 countries, including India, the UK, the USA and Germany",
        terms="Label listings as Adzuna with a link. Showing them behind a login or "
        "commercially needs a licence.",
        sync_interval=timedelta(hours=12),
        request_interval=2.5,
        credentials=("ADZUNA_APP_ID", "ADZUNA_APP_KEY"),
        supports_search=True,
        daily_requests=200,
    )

    @property
    def configured(self) -> bool:
        return bool(self.settings.adzuna_app_id and self.settings.adzuna_app_key)

    def fetch(self, client: ProviderClient) -> Iterator[Page]:
        for country in self.settings.job_sync_countries:
            if country not in _CURRENCIES:
                continue
            for words in self.settings.job_sync_queries:
                yield self._query(client, country, {"what": words, "sort_by": "date"})

    def search(self, client: ProviderClient, query: ProviderQuery) -> Iterator[Page]:
        country = query.country or self.settings.job_sync_countries[0]
        if country not in _CURRENCIES:
            return
        words = " ".join(
            [query.keywords, "intern" if query.internship else "", "remote" if query.remote else ""]
        )
        params = {"what": " ".join(words.split())}
        if query.city:
            params["where"] = query.city
        yield self._query(client, country, params)

    def _query(self, client: ProviderClient, country: str, params: dict[str, str]) -> Page:
        app_id, app_key = self.settings.adzuna_app_id, self.settings.adzuna_app_key
        assert app_id and app_key
        payload = client.get(
            f"{_URL}/{country.lower()}/search/1",
            {
                "app_id": app_id.get_secret_value(),
                "app_key": app_key.get_secret_value(),
                "results_per_page": 50,
                **params,
            },
        )
        listings = field_of(payload, "results")
        if isinstance(listings, list):
            listings = [{**raw, "_country": country} for raw in listings if isinstance(raw, dict)]
        return self.page(listings)

    def normalise(self, raw: dict[str, Any]) -> ProviderJob:
        country = raw["_country"]
        title = html_to_text(raw["title"])
        # Predicted salaries are estimates by Adzuna, not statements of the employer.
        stated = str(raw.get("salary_is_predicted", "0")) != "1"
        low = raw.get("salary_min") if stated else None
        high = raw.get("salary_max") if stated else None
        location = raw.get("location") or {}
        return ProviderJob(
            external_id=f"{country}:{raw['id']}",
            title=title[:200],
            company=(raw.get("company") or {})["display_name"][:200],
            description=html_to_text(raw["description"])[:30000],
            description_is_excerpt=True,
            application_url=raw["redirect_url"],
            source_url=raw["redirect_url"],
            location=text_or_none(location.get("display_name")),
            countries=[country],
            remote_status=detect_remote_status(title),
            employment_type="contract"
            if raw.get("contract_type") == "contract"
            else {"full_time": "full_time", "part_time": "part_time"}.get(
                raw.get("contract_time") or ""
            ),  # type: ignore[arg-type]
            category_hint=(raw.get("category") or {}).get("label") or "",
            salary_min=low or None,
            salary_max=high or None,
            salary_currency=_CURRENCIES[country] if low or high else None,
            salary_period="year" if low or high else None,
            published_at=from_iso(raw.get("created")),
        )
