from datetime import UTC, datetime, timedelta

import pytest

from app.jobs.eligibility import assess
from app.models import Job
from app.rag.priorities import may_recommend, priority_points
from app.rag.ranking import CandidateFeatures
from app.schemas.ranking import RankingPriorities
from app.utils.levels import detect_level, is_graduate_program
from app.utils.places import WORLDWIDE, normalise_location

NOW = datetime(2026, 12, 29, tzinfo=UTC)


def eligibility(location, remote="remote", text="Build services in Python."):
    place = normalise_location(location)
    result = assess(remote, list(place.countries), place.text, text)
    return result.india, result.scope


class TestEligibility:
    def test_offices(self):
        assert eligibility("Bangalore", None) == (True, None)
        assert eligibility("Berlin", None) == (False, None)
        assert eligibility("Berlin; Pune", None) == (True, None)
        assert eligibility("Headquarters", None) == (None, None)

    def test_remote(self):
        assert eligibility("India") == (True, "home")
        assert eligibility("Worldwide") == (True, "worldwide")
        assert eligibility("APAC") == (True, "countries")
        assert eligibility("USA") == (False, "countries")
        assert eligibility("Remote") == (None, "unknown")  # never taken for worldwide

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("Candidates must be based in the United States.", False),
            ("You must be located in India for this role.", True),
            ("You must be authorized to work in Canada.", False),
            ("Our customers are based in the United States.", None),
        ],
    )
    def test_restrictions_in_the_description(self, text, expected):
        assert eligibility("Remote", text=text)[0] is expected

    def test_a_restriction_in_the_text_overrules_worldwide(self):
        text = "Applicants must be based in the United Kingdom."
        assert eligibility("Worldwide", text=text) == (False, "countries")


@pytest.mark.parametrize(
    ("location", "cities", "states"),
    [
        ("Bangalore, Karnataka", ("Bengaluru",), ("Karnataka",)),
        ("Gurgaon", ("Gurugram",), ("Haryana",)),
        ("Hyderabad, Telangana, India", ("Hyderabad",), ("Telangana",)),
        ("Cochin; Bombay", ("Kochi", "Mumbai"), ("Kerala", "Maharashtra")),
        ("Berlin, Germany", (), ()),
    ],
)
def test_indian_cities_and_states(location, cities, states):
    place = normalise_location(location)
    assert set(place.cities) == set(cities)
    assert set(place.states) == set(states)
    assert WORLDWIDE not in place.countries


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Software Engineering Intern", "intern"),
        ("Graduate Engineer Trainee", "entry"),
        ("Fresher - Data Analyst", "entry"),
        ("Junior Backend Developer", "junior"),
        ("SDE II", "mid"),
        ("Senior Data Engineer", "senior"),
        ("Director of Engineering", "lead"),
        ("Data Analyst", None),  # unknown stays unknown
    ],
)
def test_levels(title, level):
    assert detect_level(title) == level


def test_graduate_programmes():
    assert is_graduate_program("Graduate Engineer Trainee")
    assert not is_graduate_program("Senior Engineer")


def candidate(level="entry", years=0.0, **changes) -> CandidateFeatures:
    values = {
        "skills": frozenset({"Python"}), "proven_skills": {}, "demonstrated_skills": frozenset(),
        "years": years, "level": level, "education_level": "bachelor",
        "preferred_locations": (), "open_to_remote": True,
    }  # fmt: skip
    accepted = CandidateFeatures.__dataclass_fields__
    return CandidateFeatures(**{k: v for k, v in (values | changes).items() if k in accepted})


def job(**changes) -> Job:
    values = {
        "title": "Developer", "location": "Pune, India", "country": "India",
        "india_eligible": True, "source_type": "JOB_AGGREGATOR", "is_graduate_program": False,
        "source_date_is_update": False,
    }  # fmt: skip
    return Job(**(values | changes))


class TestWhatMayBeRecommended:
    @pytest.mark.parametrize("level", ["senior", "lead"])
    def test_beginners_get_no_senior_jobs(self, level):
        for own in ("intern", "entry", "junior"):
            assert not may_recommend(candidate(own), job(experience_level=level))

    def test_neighbouring_levels_and_unknown_ones_stay(self):
        for level in ("intern", "entry", "junior", "mid", None):
            assert may_recommend(candidate("entry"), job(experience_level=level))
        assert not may_recommend(candidate("intern"), job(experience_level="mid"))

    def test_seniors_get_no_internships(self):
        assert not may_recommend(candidate("senior", 8), job(experience_level="intern"))
        assert may_recommend(candidate("senior", 8), job(experience_level="mid"))

    def test_years(self):
        assert not may_recommend(candidate("entry", 0), job(min_years=5))
        assert may_recommend(candidate("entry", 0), job(min_years=2))
        strict = candidate("entry", 0, strict_experience=True)
        assert not may_recommend(strict, job(min_years=2))
        assert may_recommend(strict, job(min_years=1))

    def test_strict_preference(self):
        strict = candidate("entry", strict_experience=True, job_types=("internship",))
        assert may_recommend(strict, job(experience_level="intern", employment_type="internship"))
        assert not may_recommend(strict, job(experience_level="mid"))
        assert not may_recommend(strict, job(employment_type="full_time"))
        assert may_recommend(strict, job())  # unknown is labelled, not hidden

    def test_abroad_only_if_wanted(self):
        berlin = job(location="Berlin, Germany", country="Germany", india_eligible=False)
        assert not may_recommend(candidate(), berlin)
        assert may_recommend(candidate(wanted_countries=frozenset({"Germany"})), berlin)
        unknown = job(location=None, country=None, india_eligible=None, remote_status="remote")
        assert may_recommend(candidate(), unknown)


class TestPriorities:
    def points(self, posting, weights=None, **changes):
        parts = priority_points(candidate(**changes), posting, weights or RankingPriorities(), NOW)
        return {part.key: part.points for part in parts}

    def test_everything_that_counts(self):
        best = job(
            experience_level="entry", source_type="ATS_EMPLOYER",
            source_published_at=NOW - timedelta(days=2),
        )  # fmt: skip
        assert self.points(best) == {
            "india_location": 10, "experience_level": 8, "employer_source": 4, "freshness": 3,
        }  # fmt: skip

    def test_unknown_earns_nothing(self):
        unknown = job(location=None, country=None, india_eligible=None, remote_status="remote")
        assert set(self.points(unknown).values()) == {0}

    def test_order_of_locations(self):
        remote = job(location="India", remote_status="remote")
        office = self.points(job())["india_location"]
        assert office > self.points(remote)["india_location"] > 0
        elsewhere = self.points(job(), preferred_locations=("Bangalore",))["india_location"]
        assert 0 < elsewhere < office
        assert self.points(job(), preferred_locations=("Pune",))["india_location"] == office

    def test_can_be_configured(self):
        off = RankingPriorities(india_location=0, employer_source=20)
        points = self.points(job(source_type="DIRECT_EMPLOYER"), off)
        assert "india_location" not in points
        assert points["employer_source"] == 20
