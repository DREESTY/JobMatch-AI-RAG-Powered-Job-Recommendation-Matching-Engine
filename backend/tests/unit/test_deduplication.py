import pytest

from app.jobs.deduplication import (
    canonical_url,
    dedupe_key,
    locations_compatible,
    text_similarity,
)
from app.models import Job
from tests.provider_payloads import LONG_TEXT


def test_canonical_url_ignores_tracking_but_not_the_job():
    base = canonical_url("https://www.example.com/jobs/1/?utm_source=api&ref=x#top")
    assert base == canonical_url("http://example.com/jobs/1")
    assert canonical_url("https://example.com/jobs?id=1") != canonical_url(
        "https://example.com/jobs?id=2"
    )


def test_key_ignores_legal_forms_and_spelling():
    assert dedupe_key("Müller GmbH", "Data Analyst") == dedupe_key("Muller", "data analyst")
    assert dedupe_key("Acme", "C Developer") != dedupe_key("Acme", "C++ Developer")
    assert dedupe_key("Acme", "Senior Developer") != dedupe_key("Acme", "Developer")


def test_text_similarity():
    assert text_similarity(LONG_TEXT, LONG_TEXT.upper()) == 1
    assert text_similarity(LONG_TEXT, "Something completely different about baking bread") == 0
    excerpt = LONG_TEXT[:90]
    assert text_similarity(LONG_TEXT, excerpt) < 0.5
    assert text_similarity(LONG_TEXT, excerpt, contained=True) > 0.9


@pytest.mark.parametrize(
    ("first", "second", "compatible"),
    [
        ("Berlin, Germany", "Munich, Germany", False),
        ("Berlin, Germany", "Berlin", True),
        ("Germany", "Berlin, Germany", True),
        (None, "Berlin", True),
    ],
)
def test_locations(first, second, compatible):
    fields = {"location": second, "country": "Germany", "remote_status": None}
    assert locations_compatible(Job(location=first, country="Germany"), fields) is compatible
