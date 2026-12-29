from datetime import date

import pytest

from app.resume.extractor import extract_profile, split_sections
from app.utils.text import clean_text
from tests.builders import RESUME_LINES

TODAY = date(2025, 6, 15)


@pytest.fixture(scope="module")
def result():
    return extract_profile("\n".join(RESUME_LINES), TODAY)


def test_contact_details(result):
    assert result.profile.name == "Priya Sharma"
    assert result.profile.email == "priya.sharma@example.com"
    assert result.profile.phone == "+91 98765 43210"
    assert result.profile.headline == "Data Analyst"


def test_skills_come_from_the_skills_section_and_the_rest_of_the_text(result):
    skills = result.profile.skills
    assert {"Python", "SQL", "Tableau", "Excel", "Docker"} <= set(skills)
    assert "Zoho Books" in skills  # unknown to the taxonomy, but listed explicitly
    assert {"Pandas", "XGBoost"} <= set(skills)  # only mentioned in experience and projects
    assert len(skills) == len({s.lower() for s in skills})


def test_experience_entries(result):
    first, second = result.profile.experience
    assert (first.title, first.company, first.period) == (
        "Data Analyst", "Acme Retail", "Jan 2023 - Dec 2024",
    )  # fmt: skip
    assert "40 store managers" in first.description
    assert "Pandas" not in first.description
    assert (second.title, second.company) == ("Analyst Intern", "Beta Corp")


def test_years_of_experience_and_level(result):
    # The internship of 7 months is listed, but is not professional experience.
    assert result.profile.years_experience == 2.0
    assert result.profile.experience_level == "mid"


def test_education_projects_and_certifications(result):
    [education] = result.profile.education
    assert education.level == "bachelor"
    assert education.institution == "Pune University"
    assert education.degree == "B.Tech in Computer Science"
    assert [p.name for p in result.profile.projects] == ["Churn Prediction"]
    assert result.profile.certifications == ["Google Data Analytics Certificate"]


def test_overlapping_jobs_are_not_counted_twice():
    text = """EXPERIENCE
Engineer, A Corp, Jan 2020 - Dec 2021
Consultant, B Corp, Jan 2021 - Dec 2021"""
    assert extract_profile(text, TODAY).profile.years_experience == 2.0


def test_current_position_counts_until_today():
    text = "EXPERIENCE\nSenior Engineer, A Corp\n06/2020 - Present"
    profile = extract_profile(text, TODAY).profile
    assert profile.years_experience == 5.0
    assert profile.experience_level == "senior"


def test_stated_years_are_used_without_dated_entries():
    text = "Jane Doe\nBackend developer with 6+ years of professional experience in Java."
    profile = extract_profile(text, TODAY).profile
    assert profile.years_experience == 6
    assert profile.experience_level == "senior"


def test_education_split_over_two_lines():
    text = """EDUCATION
Stanford University
Master of Science in Statistics
2015 - 2017
Pune College
B.Sc Mathematics, 2012 - 2015"""
    education = extract_profile(text, TODAY).profile.education
    assert [(e.institution, e.level) for e in education] == [
        ("Stanford University", "master"),
        ("Pune College", "bachelor"),
    ]
    assert education[0].year == "2015 - 2017"


def test_unstructured_text_yields_warnings_instead_of_errors():
    result = extract_profile("Just a few sentences without any structure at all.", TODAY)
    assert len(result.warnings) == 3
    assert result.profile.experience == []


def test_headings_are_recognised_with_decoration_and_inline_content():
    sections = split_sections(clean_text("Jane\n~ WORK EXPERIENCE ~\nDev\nSkills: Go, Rust"))
    assert sections["experience"] == ["Dev"]
    assert sections["skills"] == ["Go, Rust"]
