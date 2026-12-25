import numpy as np
import pytest
from pydantic import ValidationError

from app.models import CandidateProfile, Job
from app.rag.ranking import (
    RELATED_CREDIT,
    CandidateFeatures,
    SemanticSignals,
    score_match,
    semantic_similarity,
)
from app.schemas.ranking import RankingWeights

SIGNALS = SemanticSignals(cosine=0.5, overall=0.5, experience_relevance=0.5)


def profile(**overrides) -> CandidateProfile:
    return CandidateProfile(
        **{
            "skills": ["Python", "PostgreSQL", "TensorFlow"],
            "experience": [
                {"title": "Developer", "company": "A", "period": "", "description": "Used Python."}
            ],
            "projects": [],
            "education": [{"degree": "B.Sc", "institution": "", "level": "bachelor", "year": ""}],
            "years_experience": 3,
            "experience_level": "mid",
            "preferred_locations": [],
            "open_to_remote": True,
            **overrides,
        }
    )


def job(**overrides) -> Job:
    return Job(
        **{
            "required_skills": ["Python", "SQL"],
            "preferred_skills": [],
            "min_years": 2,
            "max_years": 5,
            "experience_level": "mid",
            "education_level": "bachelor",
            "education_requirement": "",
            "location": "Pune, India",
            "is_remote": False,
            **overrides,
        }
    )


def score(candidate=None, target=None, weights=None, signals=SIGNALS):
    features = CandidateFeatures.from_profile(candidate or profile())
    return score_match(features, target or job(), signals, weights or RankingWeights())


def component(result, key):
    return next((c for c in result.components if c.key == key), None)


def test_overall_score_is_the_weighted_mean_of_the_components():
    result = score(target=job(preferred_skills=["Docker"]))
    expected = sum(c.score * c.weight for c in result.components)
    assert result.score == pytest.approx(expected, abs=0.1)
    assert sum(c.weight for c in result.components) == pytest.approx(1, abs=0.001)


def test_known_score():
    # required 1.0, experience 0.6*1 + 0.4*0.5 = 0.8, education 1.0, level 1.0, semantic 0.5
    expected = (0.30 * 0.5 + 0.30 + 0.12 * 0.8 + 0.06 + 0.08) / (0.30 + 0.30 + 0.12 + 0.06 + 0.08)
    assert score().score == pytest.approx(expected * 100, abs=0.06)


def test_skill_statuses():
    result = score(target=job(required_skills=["SQL", "PyTorch", "Rust"], preferred_skills=[]))
    by_name = {s.skill: s for s in result.skills}
    assert (by_name["SQL"].status, by_name["SQL"].via) == ("matched", "PostgreSQL")
    assert (by_name["PyTorch"].status, by_name["PyTorch"].via) == ("related", "TensorFlow")
    assert by_name["Rust"].status == "missing"
    assert component(result, "required_skills").score == pytest.approx(
        100 * (1 + RELATED_CREDIT) / 3, abs=0.1
    )
    assert result.skill_match_percent == pytest.approx(33.3)  # related skills do not count


def test_skill_names_outside_the_taxonomy_match_case_insensitively():
    result = score(profile(skills=["zoho books"]), job(required_skills=["Zoho Books"]))
    assert result.skill_match_percent == 100


def test_demonstrated_requires_a_mention_in_experience_or_projects():
    by_name = {s.skill: s for s in score().skills}
    assert by_name["Python"].demonstrated
    assert not by_name["SQL"].demonstrated


def test_adding_a_required_skill_never_lowers_the_score():
    target = job(required_skills=["Python", "Rust", "Go"])
    before = score(profile(), target).score
    assert score(profile(skills=["Python", "Rust"]), target).score > before


def test_components_without_information_are_left_out():
    result = score(
        profile(),
        job(required_skills=[], education_level="none", min_years=None),
        signals=SemanticSignals(0.5, 0.5, None),
    )
    assert {c.key for c in result.components} == {"semantic", "level"}
    assert result.skill_match_percent is None
    assert result.education_compatibility == "not_specified"
    assert result.experience_compatibility == "not_specified"


@pytest.mark.parametrize(
    ("years", "compatibility"), [(0, "weak"), (1, "partial"), (2, "strong"), (4, "strong")]
)
def test_experience_compatibility(years, compatibility):
    assert score(profile(years_experience=years)).experience_compatibility == compatibility


def test_entry_job_accepts_candidates_without_experience():
    result = score(
        profile(years_experience=0, experience=[]),
        job(min_years=0, max_years=1),
        signals=SemanticSignals(0.5, 0.5, None),
    )
    assert component(result, "experience").score == 100


def test_overqualification_is_a_mild_penalty():
    result = score(profile(years_experience=15), job(max_years=5))
    assert "overqualified" in result.experience_detail
    assert result.experience_compatibility == "partial"


@pytest.mark.parametrize(
    ("held", "needed", "expected"),
    [("master", "bachelor", 100), ("bachelor", "master", 50), ("diploma", "master", 20)],
)
def test_education(held, needed, expected):
    candidate = profile(education=[{"degree": "", "institution": "", "level": held, "year": ""}])
    assert component(score(candidate, job(education_level=needed)), "education").score == expected


def test_location():
    pune = profile(preferred_locations=["Pune"])
    assert component(score(pune), "location").score == 100
    assert component(score(pune, job(location="Berlin, Germany")), "location").score == 0
    assert component(score(), "location") is None  # no preference stated
    remote = job(location="Remote", is_remote=True)
    assert component(score(pune, remote), "location").score == 100
    on_site = profile(preferred_locations=["Pune"], open_to_remote=False)
    assert component(score(on_site, remote), "location").score == 0


def test_level_distance():
    levels = ["intern", "entry", "mid", "senior", "lead"]
    scores = [
        component(score(profile(experience_level="intern"), job(experience_level=x)), "level").score
        for x in levels
    ]
    assert scores == [100, 60, 25, 0, 0]


def test_weights_change_the_result_and_zero_removes_a_component():
    signals = SemanticSignals(cosine=0.1, overall=0.0, experience_relevance=0.0)
    only_skills = RankingWeights(
        semantic=0, required_skills=1, preferred_skills=0, experience=0, education=0, location=0,
        level=0,
    )  # fmt: skip
    result = score(weights=only_skills, signals=signals)
    assert [c.key for c in result.components] == ["required_skills"]
    assert result.score == 100
    assert score(signals=signals).score < 100


def test_invalid_weights_are_rejected():
    with pytest.raises(ValidationError):
        RankingWeights(semantic=-0.1)
    with pytest.raises(ValidationError):
        RankingWeights(semantic=0, required_skills=0)


def test_semantic_similarity_averages_the_best_match_per_job_passage():
    candidate = np.array([[1, 0], [0, 1]], dtype=np.float32)
    target = np.array([[1, 0], [0.6, 0.8]], dtype=np.float32)
    assert semantic_similarity(candidate, target) == pytest.approx((1 + 0.8) / 2)
    assert semantic_similarity(np.zeros((0, 0), dtype=np.float32), target) == 0
