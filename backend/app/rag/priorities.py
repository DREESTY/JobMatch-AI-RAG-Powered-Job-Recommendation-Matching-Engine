"""Which jobs may be recommended, and which of them come first.

The match score in ``ranking`` says how well a job fits. This module adds two things that
are kept apart from it: hard limits (a job that nobody in India can take, or one that
is far too senior) and priority points that order the rest. Both are explained to the user.
"""

from datetime import datetime
from typing import Protocol

from app.rag.ranking import CandidateFeatures, matches_place
from app.schemas.matching import PriorityPoint
from app.schemas.ranking import RankingPriorities
from app.utils.levels import EXPERIENCE_ORDER

# Levels that "only jobs that fit my experience" lets through.
_STRICT_LEVELS: dict[str, frozenset[str]] = {
    "intern": frozenset({"intern", "entry"}),
    "entry": frozenset({"intern", "entry", "junior"}),
    "junior": frozenset({"entry", "junior"}),
    "mid": frozenset({"junior", "mid"}),
    "senior": frozenset({"mid", "senior"}),
    "lead": frozenset({"senior", "lead"}),
}


class JobFacts(Protocol):
    location: str | None
    remote_status: str | None
    remote_scope: str | None
    india_eligible: bool | None
    experience_level: str | None
    employment_type: str | None
    is_graduate_program: bool
    min_years: float | None
    source_published_at: datetime | None
    source_date_is_update: bool

    @property
    def countries(self) -> list[str]: ...

    @property
    def is_direct(self) -> bool: ...


def may_recommend(features: CandidateFeatures, job: JobFacts) -> bool:
    return _reachable(features, job) and _suitable_level(features, job)


def _reachable(features: CandidateFeatures, job: JobFacts) -> bool:
    """Abroad only if the candidate named that country as a preferred location."""
    return job.india_eligible is not False or bool(features.wanted_countries & set(job.countries))


def _suitable_level(features: CandidateFeatures, job: JobFacts) -> bool:
    """A level that the job does not state is unknown and never excludes it."""
    if features.strict_experience:
        if features.job_types and job.employment_type not in {None, *features.job_types}:
            return False
        if job.experience_level not in {None, *_STRICT_LEVELS[features.level]}:
            return False
        return job.min_years is None or job.min_years <= features.years + 1
    if job.min_years is not None and job.min_years > features.years + 4:
        return False
    if job.experience_level is None:
        return True
    distance = EXPERIENCE_ORDER[job.experience_level] - EXPERIENCE_ORDER[features.level]
    # Junior to senior is still too far; mid to internship is a step back nobody asked for.
    return -2 < distance < 1.5


def priority_points(
    features: CandidateFeatures, job: JobFacts, weights: RankingPriorities, now: datetime
) -> list[PriorityPoint]:
    parts = {
        "india_location": ("India location", _location(features, job)),
        "experience_level": ("Level and type", _level(features, job)),
        "employer_source": ("Employer source", _source(job)),
        "freshness": ("Freshness", _freshness(job, now)),
    }
    return [
        PriorityPoint(
            key=key,
            label=label,
            points=round(share * getattr(weights, key), 1),
            maximum=getattr(weights, key),
            detail=detail,
        )
        for key, (label, (share, detail)) in parts.items()
        if getattr(weights, key) > 0
    ]


def _location(features: CandidateFeatures, job: JobFacts) -> tuple[float, str]:
    if job.remote_status == "remote":
        if job.india_eligible is None:
            return 0.0, "Remote, but the listing does not say who can apply"
        if job.india_eligible:
            share = 0.8 if features.open_to_remote else 0.3
            return share, "Remote and open to people in India"
        return 0.0, "Remote, but not open to people in India"
    if job.india_eligible:
        if not features.preferred_locations:
            return 1.0, "In India"
        if any(matches_place(place, job) for place in features.preferred_locations):
            return 1.0, "In India, at a preferred location"
        return 0.5, "In India, but not at a preferred location"
    if job.india_eligible is None:
        return 0.0, "The listing does not state a country"
    return 0.5, "Abroad, in a country you prefer"


def _level(features: CandidateFeatures, job: JobFacts) -> tuple[float, str]:
    if features.job_types and job.employment_type not in {None, *features.job_types}:
        return 0.0, "Not the kind of employment you look for"
    if job.is_graduate_program and features.level in {"intern", "entry", "junior"}:
        return 1.0, "A programme for graduates"
    if job.experience_level is None:
        return 0.0, "The job does not state a level"
    distance = abs(EXPERIENCE_ORDER[job.experience_level] - EXPERIENCE_ORDER[features.level])
    share = {0: 1.0, 0.5: 0.8, 1: 0.4}.get(distance, 0.0)
    return share, f"Your level: {features.level}; job level: {job.experience_level}"


def _source(job: JobFacts) -> tuple[float, str]:
    if job.is_direct:
        return 1.0, "Published by the employer"
    return 0.0, "Found through a job board"


def _freshness(job: JobFacts, now: datetime) -> tuple[float, str]:
    if job.source_published_at is None:
        return 0.0, "No publication date stated"
    days = max(0, (now - job.source_published_at).days)
    share = 1.0 if days <= 7 else 0.5 if days <= 30 else 0.0
    verb = "Updated" if job.source_date_is_update else "Published"
    when = "today" if days == 0 else "1 day ago" if days == 1 else f"{days} days ago"
    return share, f"{verb} {when}"
