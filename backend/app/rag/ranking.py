"""Transparent candidate-job ranking.

    score = 100 * sum(w_i * s_i) / sum(w_i)     over the components that apply

Each s_i is between 0 and 1. A component without information on either side (for
example a job that states no education requirement) is left out, instead of counting
as a hidden bonus or penalty. The result orders jobs by fit; it is not a probability
of being hired.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np

from app.models import CandidateProfile, Job
from app.rag.embeddings import Vectors
from app.schemas.matching import MatchResult, ScoreComponent, SkillMatch
from app.schemas.ranking import RankingWeights
from app.utils.levels import EDUCATION_ORDER, EXPERIENCE_ORDER
from app.utils.places import countries_of, find_place
from app.utils.skills import expand_skills, extract_skills, normalize_skills, related_skills

# Credit for a related tool (e.g. TensorFlow where PyTorch is required).
RELATED_CREDIT = 0.4
# Distance in EXPERIENCE_ORDER -> score. Entry and junior are half a step apart.
_LEVEL_SCORES = {0: 1.0, 0.5: 0.8, 1: 0.6, 1.5: 0.4, 2: 0.25}

_LABELS = {
    "semantic": "Semantic similarity",
    "required_skills": "Required skills",
    "preferred_skills": "Preferred skills",
    "experience": "Relevant experience",
    "education": "Education",
    "location": "Location",
    "level": "Seniority level",
}


@dataclass(frozen=True)
class CandidateFeatures:
    """Profile data prepared once and then reused for every job."""

    proven_skills: dict[str, str]  # skill -> listed skill that proves it
    demonstrated_skills: frozenset[str]  # also mentioned in experience or projects
    years: float
    level: str
    education_level: str
    preferred_locations: tuple[str, ...]
    open_to_remote: bool
    # Countries of the preferred locations, or India without any.
    wanted_countries: frozenset[str] = frozenset({"India"})
    job_types: tuple[str, ...] = ()
    strict_experience: bool = False

    @classmethod
    def from_profile(
        cls, profile: CandidateProfile, extra_skills: tuple[str, ...] = ()
    ) -> "CandidateFeatures":
        practice = "\n".join(
            [
                *(f"{job['title']}\n{job['description']}" for job in profile.experience),
                *(f"{item['name']}\n{item['description']}" for item in profile.projects),
            ]
        )
        levels = [item["level"] for item in profile.education]
        return cls(
            proven_skills=expand_skills(normalize_skills([*profile.skills, *extra_skills])),
            demonstrated_skills=frozenset(expand_skills(extract_skills(practice))),
            years=profile.years_experience,
            level=profile.experience_level,
            education_level=max(levels, key=EDUCATION_ORDER.__getitem__, default="none"),
            preferred_locations=tuple(place.lower() for place in profile.preferred_locations),
            open_to_remote=profile.open_to_remote,
            wanted_countries=countries_of(tuple(profile.preferred_locations))
            or frozenset({"India"}),
            job_types=tuple(profile.preferred_job_types or ()),
            strict_experience=bool(profile.strict_experience),
        )


@dataclass(frozen=True)
class SemanticSignals:
    cosine: float  # raw, for display
    overall: float  # scaled to 0-1
    experience_relevance: float | None  # scaled to 0-1; None without experience passages


def semantic_similarity(candidate: Vectors, job: Vectors) -> float:
    """Average over the job's passages of the closest candidate passage.

    Asking "how well is each part of this job covered by some part of the resume"
    is more robust than comparing one averaged vector per document.
    """
    if candidate.size == 0 or job.size == 0:
        return 0.0
    return float(np.max(job @ candidate.T, axis=1).mean())


def score_match(
    features: CandidateFeatures, job: Job, semantic: SemanticSignals, weights: RankingWeights
) -> MatchResult:
    skills = [
        *_match_skills(features, job.required_skills, "required"),
        *_match_skills(features, job.preferred_skills, "preferred"),
    ]
    required = [s for s in skills if s.importance == "required"]
    preferred = [s for s in skills if s.importance == "preferred"]

    experience_score, experience_fit, experience_detail = _experience(features, job, semantic)
    education_score, education_fit, education_detail = _education(features, job)

    parts: dict[str, tuple[float, str] | None] = {
        "semantic": (semantic.overall, "How closely the resume text covers the job description"),
        "required_skills": _skill_part(required),
        "preferred_skills": _skill_part(preferred),
        "experience": (experience_score, experience_detail)
        if experience_score is not None
        else None,
        "education": (education_score, education_detail) if education_score is not None else None,
        "location": _location(features, job),
        "level": _level(features, job),
    }
    applicable = {
        key: (part, getattr(weights, key))
        for key, part in parts.items()
        if part is not None and getattr(weights, key) > 0
    }
    total_weight = sum(weight for _, weight in applicable.values())
    components = [
        ScoreComponent(
            key=key,
            label=_LABELS[key],
            score=round(score * 100, 1),
            weight=round(weight / total_weight, 4),
            detail=detail,
        )
        for key, ((score, detail), weight) in applicable.items()
    ]
    overall = (
        sum(score * weight for (score, _), weight in applicable.values()) / total_weight
        if total_weight
        else 0.0
    )
    matched = sum(s.status == "matched" for s in required)
    return MatchResult(
        score=round(overall * 100, 1),
        components=components,
        skills=skills,
        skill_match_percent=round(100 * matched / len(required), 1) if required else None,
        experience_compatibility=experience_fit,
        experience_detail=experience_detail,
        education_compatibility=education_fit,
        education_detail=education_detail,
        semantic_similarity=round(semantic.cosine, 4),
    )


def _match_skills(
    features: CandidateFeatures, wanted: list[str], importance: str
) -> list[SkillMatch]:
    known = {skill.lower(): (skill, via) for skill, via in features.proven_skills.items()}
    matches = []
    for skill in wanted:
        if entry := known.get(skill.lower()):
            name, via = entry
            matches.append(
                SkillMatch(
                    skill=skill,
                    status="matched",
                    importance=importance,
                    via=via if via != name else None,
                    demonstrated=name in features.demonstrated_skills,
                )
            )
            continue
        related = sorted(related_skills(skill) & features.proven_skills.keys())
        matches.append(
            SkillMatch(
                skill=skill,
                status="related" if related else "missing",
                importance=importance,
                via=related[0] if related else None,
            )
        )
    return matches


def _skill_part(skills: list[SkillMatch]) -> tuple[float, str] | None:
    if not skills:
        return None
    matched = sum(s.status == "matched" for s in skills)
    related = sum(s.status == "related" for s in skills)
    detail = f"{matched} of {len(skills)} matched"
    if related:
        detail += f", {related} covered by a related skill"
    return (matched + RELATED_CREDIT * related) / len(skills), detail


def _experience(
    features: CandidateFeatures, job: Job, semantic: SemanticSignals
) -> tuple[float | None, str, str]:
    """60% years of experience, 40% how relevant past work is to this job."""
    if job.min_years is None:
        detail = "The job does not state years of experience"
        return semantic.experience_relevance, "not_specified", detail
    years, needed = features.years, job.min_years
    wanted = f"{needed:g}-{job.max_years:g}" if job.max_years is not None else f"{needed:g}+"
    detail = f"You have {years:g} years; the job asks for {wanted}"
    if years < needed:
        years_fit = years / needed
    elif job.max_years is not None and years > job.max_years + 3:
        years_fit = 0.7
        detail += " (you may be seen as overqualified)"
    else:
        years_fit = 1.0
    fit = "strong" if years_fit >= 0.9 else "partial" if years_fit >= 0.5 else "weak"
    if semantic.experience_relevance is None:
        # Nothing to judge relevance by: years alone, which is also 1.0 for "0+ years".
        return years_fit, fit, detail
    return 0.6 * years_fit + 0.4 * semantic.experience_relevance, fit, detail


def _education(features: CandidateFeatures, job: Job) -> tuple[float | None, str, str]:
    if job.education_level == "none":
        return None, "not_specified", "The job does not state an education requirement"
    held = EDUCATION_ORDER[features.education_level]
    needed = EDUCATION_ORDER[job.education_level]
    wanted = job.education_requirement or f"{job.education_level.capitalize()} level"
    if held >= needed:
        return 1.0, "meets", f"Your {features.education_level} level meets: {wanted}"
    if held == 0:
        return 0.0, "below", f"No degree found in your profile; the job asks for: {wanted}"
    detail = f"Your {features.education_level} level is below: {wanted}"
    return (0.5 if needed - held == 1 else 0.2), "below", detail


def _location(features: CandidateFeatures, job: Job) -> tuple[float, str] | None:
    if job.is_remote and features.open_to_remote:
        # Many remote jobs only accept candidates from certain countries.
        if job.countries and not features.wanted_countries & set(job.countries):
            return 0.0, f"Remote, but only open to candidates in: {job.location}"
        if not job.countries and job.india_eligible is False:
            return 0.0, "Remote, but the description limits it to another country"
        if not job.countries and job.remote_scope == "unknown":
            return 0.5, "Remote, but the listing does not say from which countries"
        return 1.0, "Remote, which you are open to"
    if not features.preferred_locations:
        return None
    if job.is_remote and not job.location:
        return 0.0, "Remote, which you are not looking for"
    if not job.location:
        return None
    if any(matches_place(place, job) for place in features.preferred_locations):
        return 1.0, f"{job.location} is one of your preferred locations"
    return 0.0, f"{job.location} is not among your preferred locations"


def matches_place(wanted: str, job: Any) -> bool:
    """Whether a job is at a preferred location, in any spelling of its name."""
    location = (job.location or "").lower()
    place = find_place(wanted)
    if place is None:
        return bool(location) and (wanted.lower() in location or location in wanted.lower())
    if place.is_city:
        return any(name.lower() in location for name in place.city_names)
    return bool(place.countries & set(job.countries))


def _level(features: CandidateFeatures, job: Job) -> tuple[float, str] | None:
    if job.experience_level is None:
        return None
    distance = abs(EXPERIENCE_ORDER[features.level] - EXPERIENCE_ORDER[job.experience_level])
    detail = f"Your level: {features.level}; job level: {job.experience_level}"
    return _LEVEL_SCORES.get(distance, 0.0), detail
