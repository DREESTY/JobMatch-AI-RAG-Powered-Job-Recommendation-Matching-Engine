"""Resumes in different layouts. The people and companies are invented."""

from datetime import date

from app.resume.extractor import extract_profile, summarise_experience

TODAY = date(2026, 6, 15)


def read(text):
    return extract_profile(text, TODAY)


STUDENT = """ROHAN MEHTA
rohan@example.com | +91 90000 11111 | Bengaluru

EDUCATION
B.Tech in Computer Science, Example Institute of Technology, 2023 - 2027

INTERNSHIPS
Machine Learning Intern, Orbit Labs
May 2025 - Jul 2025
- Trained text classifiers with PyTorch.

ACADEMIC PROJECTS
Resume Parser
- Built with Python and spaCy.
Traffic Forecast
- Compared LSTM models in TensorFlow.

TECHNICAL SKILLS
Languages: Python, Java, SQL
Libraries: PyTorch, Scikit-learn

CERTIFICATIONS
- Deep Learning Specialization, Example Academy,
completed with distinction
- SQL for Data Science

LANGUAGES
English, Hindi
"""


def test_student_with_an_internship():
    result = read(STUDENT)
    profile = result.profile
    assert (profile.years_experience, profile.experience_level) == (0, "intern")
    [entry] = profile.experience
    assert (entry.kind, entry.company) == ("internship", "Orbit Labs")
    summary = summarise_experience([entry.model_dump()], TODAY)
    assert (summary.professional_months, summary.internship_months) == (0, 3)
    assert [project.name for project in profile.projects] == ["Resume Parser", "Traffic Forecast"]
    assert len(profile.certifications) == 2
    assert profile.certifications[0].endswith("completed with distinction")
    assert {"Python", "Java", "PyTorch", "TensorFlow"} <= set(profile.skills)
    assert not {"English", "Hindi"} & set(profile.skills)
    assert any("do not count" in warning for warning in result.warnings)


def test_internship_inside_work_experience_is_recognised():
    profile = read("""WORK EXPERIENCE
Software Engineer | Nimbus Systems | Jul 2024 - Present
- Maintains Java services.
Software Engineering Intern | Nimbus Systems | Jan 2024 - Jun 2024
- Wrote unit tests.
Research Assistant | Example University | Jan 2023 - Dec 2023
- Annotated speech data.
""").profile
    assert [entry.kind for entry in profile.experience] == [
        "professional", "internship", "research",
    ]  # fmt: skip
    assert profile.years_experience == 1.9  # until this month


def test_projects_never_become_experience():
    result = read("""PROJECTS
Chat Application | Jan 2024 - Dec 2025
- Built with React and Node.js.

SKILLS
React, Node.js
""")
    assert result.profile.experience == []
    assert result.profile.years_experience == 0
    assert result.profile.experience_level in {"intern", "entry"}


def test_graduate_trainee_is_a_job():
    [entry] = read("""EXPERIENCE
Graduate Engineer Trainee, Delta Motors
Jul 2025 - Present
- Tests brake controllers.
""").profile.experience
    assert entry.kind == "professional"


def test_dates_beat_the_claim_in_the_summary():
    profile = read("""SUMMARY
Engineer with 10+ years of experience.
EXPERIENCE
Engineer, A Corp
Jun 2024 - Jun 2026
- Work.
""").profile
    assert 2 <= profile.years_experience <= 2.1


def test_years_in_a_job_description_are_not_the_candidates():
    profile = read("""PROJECTS
Salary Predictor
- Predicts pay for people with 8 years of experience.
""").profile
    assert profile.years_experience == 0


def test_undated_jobs_are_not_guessed():
    result = read("""EXPERIENCE
Web Developer, B Corp
- Built sites with Django.
""")
    assert result.profile.years_experience == 0
    assert result.profile.confidence["years_experience"] == "low"
    assert any("no dates" in warning for warning in result.warnings)


def test_confidence_reflects_what_was_found():
    good = read(STUDENT).profile.confidence
    assert good["experience"] == "high"
    assert good["skills"] == "high"
    empty = read("Just a few sentences without structure.").profile.confidence
    assert empty["skills"] == empty["experience"] == empty["education"] == "low"


def test_numeric_dates_and_experience_split_over_lines():
    [entry] = read("""PROFESSIONAL EXPERIENCE
Orion Bank
Senior Data Analyst
03/2021 – 09/2023
• Reported to the risk team with Power BI.
""").profile.experience
    assert (entry.title, entry.company) == ("Senior Data Analyst", "Orion Bank")
    assert read("EXPERIENCE\nAnalyst, X\n03/2021 – 09/2023").profile.years_experience == 2.6
