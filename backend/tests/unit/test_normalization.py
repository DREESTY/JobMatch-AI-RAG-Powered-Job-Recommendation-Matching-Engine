import pytest

from app.jobs.normalization import job_fields, normalise_title
from app.jobs.preprocessing import classify_category
from app.jobs.schemas import ProviderJob
from app.services.catalogue_service import provider_query
from app.utils.places import find_place, normalise_location, place_in_query
from tests.provider_payloads import LONG_TEXT


def listing(**overrides) -> ProviderJob:
    return ProviderJob(
        **{
            "external_id": "1",
            "title": "Developer",
            "company": "Acme",
            "description": "Work with a friendly team on software that people use every day.",
            "application_url": "https://example.com/1",
            "source_url": "https://example.com/1",
            **overrides,
        }
    )


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Python  Developer (m/w/d)", "Python Developer"),
        ("Data Analyst (all genders)", "Data Analyst"),
        ("Ingénieur Projets (F/H)", "Ingénieur Projets"),
        ("Engineer - Req #12345", "Engineer"),
        ("Engineer (Remote, India)", "Engineer (Remote, India)"),
        ("C++ Developer", "C++ Developer"),
    ],
)
def test_titles(raw, clean):
    assert normalise_title(raw) == clean


@pytest.mark.parametrize(
    ("raw", "text", "countries"),
    [
        ("Bangalore", "Bengaluru, India", ("India",)),
        ("Zurich HQ", "Zurich, Switzerland", ("Switzerland",)),
        ("🇬🇧 London", "London, United Kingdom", ("United Kingdom",)),
        ("USA", "United States", ("United States",)),
        ("Austin, TX", "Austin, TX", ("United States",)),
        ("Remote - Germany", "Germany", ("Germany",)),
        ("USA, Canada", "USA, Canada", ("United States", "Canada")),
        ("Anywhere in the World", "Worldwide", ()),
        ("Unterentfelden", "Unterentfelden", ()),  # unknown towns get no guessed country
        ("Darmstadt, DE", "Darmstadt, DE", ()),  # Germany or Delaware
        ("Remote", None, ()),
        ("Not specified", None, ()),
        ("", None, ()),
        (None, None, ()),
    ],
)
def test_locations(raw, text, countries):
    location = normalise_location(raw)
    assert (location.text, location.countries) == (text, countries)


def test_regions_and_long_country_lists():
    europe = normalise_location("Europe")
    assert europe.text == "Europe"
    assert {"Germany", "France"} <= set(europe.countries)
    stated = normalise_location(None, ["India", "Japan", "Kenya", "Peru", "GB"])
    assert stated.text == "India, Japan, Kenya and 2 more"
    assert stated.countries[-1] == "United Kingdom"


def test_places_in_queries():
    assert find_place("bangalore").name == "Bengaluru"
    assert find_place("Atlantis") is None
    assert place_in_query("Data Analyst Intern in Bangalore")[0].name == "Bengaluru"
    assert place_in_query("AI Engineer in Europe")[0].name == "Europe"
    assert place_in_query("find jobs for us") is None
    assert place_in_query("developer jobs in US")[0].name == "United States"


def test_unknown_values_stay_unknown():
    fields = job_fields(listing(), "Test")
    for name in (
        "location", "country", "remote_status", "employment_type", "experience_level",
        "min_years", "salary_min", "salary_currency", "salary_text", "source_published_at",
        "expires_at",
    ):  # fmt: skip
        assert fields[name] is None, name
    assert fields["education_level"] == "none"


def test_values_are_derived_from_explicit_wording_only():
    fields = job_fields(listing(title="Senior Python Developer", description=LONG_TEXT), "Test")
    assert fields["experience_level"] == "senior"
    assert fields["min_years"] == 3
    assert {"Python", "SQL", "Docker"} <= set(fields["required_skills"])
    by_years = job_fields(listing(description=LONG_TEXT), "Test")
    assert by_years["experience_level"] == "mid"
    # Words such as "contract" or "interns" in the text do not describe the job itself.
    text = "Negotiate contracts with customers and mentor our interns every week."
    assert job_fields(listing(description=text), "Test")["employment_type"] is None
    company_age = "Our company has 40 years of experience in building software for airports."
    assert job_fields(listing(description=company_age), "Test")["min_years"] is None


def test_urls_and_description_are_preserved():
    url = "https://example.com/apply?utm_source=api&job=1"
    fields = job_fields(listing(application_url=url, description=LONG_TEXT), "Test")
    assert fields["original_application_url"] == url
    assert fields["description"] == LONG_TEXT


@pytest.mark.parametrize(
    ("title", "category"),
    [
        ("Account Executive", "Sales"),
        ("Mechanical Engineer", "Engineering & Trades"),
        ("Head of Product", "Product & Management"),
        ("Customer Success Manager", "Customer Support"),
        ("Recruiter", "Human Resources"),
        ("Software Engineer", "Software Engineering"),
    ],
)
def test_categories_beyond_technology(title, category):
    assert classify_category(title) == category


@pytest.mark.parametrize(
    ("text", "keywords", "country", "city", "internship", "entry", "remote"),
    [
        ("Python Developer Intern in India", "Python Developer", "IN", None, True, False, False),
        ("Data Analyst Intern in Bangalore", "Data Analyst", "IN", "Bengaluru", True, False, False),
        ("Machine Learning Engineer remote", "Machine Learning Engineer", None, None, False, False,
         True),
        ("Entry-level Software Engineer", "Software Engineer", None, None, False, True, False),
        ("NLP Research Intern", "NLP Research", None, None, True, False, False),
        ("AI Engineer in Europe", "AI Engineer", None, None, False, False, False),
    ],
)  # fmt: skip
def test_example_queries_for_providers(text, keywords, country, city, internship, entry, remote):
    query = provider_query(text)
    assert query.keywords == keywords
    assert (query.country, query.city) == (country, city)
    assert (query.internship, query.entry_level, query.remote) == (internship, entry, remote)
