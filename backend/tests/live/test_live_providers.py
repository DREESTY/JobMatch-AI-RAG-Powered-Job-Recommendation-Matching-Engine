"""Optional smoke tests against the real APIs: LIVE_PROVIDER_TESTS=1 pytest tests/live

One small request each. They show whether a provider changed its format.
"""

import os

import pytest

from app.jobs.normalization import job_fields
from app.jobs.providers import all_providers
from app.jobs.providers.base import ProviderClient
from tests.provider_payloads import settings_with

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("LIVE_PROVIDER_TESTS") != "1", reason="set LIVE_PROVIDER_TESTS=1"
    ),
]


@pytest.mark.parametrize("key", ["arbeitnow", "remotive", "himalayas", "jobicy"])
def test_provider_delivers_usable_listings(key):
    settings = settings_with(job_sync_max_pages=1)
    provider = all_providers(settings)[key]
    with ProviderClient(settings) as client:
        page = next(provider.fetch(client))
    assert page.jobs
    assert page.invalid <= len(page.jobs) * 0.1
    for listing in page.jobs:
        fields = job_fields(listing, provider.info.name)
        assert fields["original_application_url"].startswith("https://")
        assert fields["source_published_at"] is not None
