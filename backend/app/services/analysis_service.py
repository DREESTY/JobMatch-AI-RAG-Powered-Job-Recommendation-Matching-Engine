"""Skill-gap analysis and dashboard aggregates, computed from stored recommendations."""

from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Job, Recommendation, User
from app.rag.ranking import CandidateFeatures, score_match
from app.rag.retriever import JobRetriever
from app.repositories import jobs as job_repository
from app.repositories import recommendations as recommendation_repository
from app.repositories import users
from app.schemas.jobs import JobSummary
from app.schemas.matching import (
    CategoryCoverage,
    CategorySummary,
    DashboardResponse,
    MatchResult,
    PossessedSkill,
    ScoreBucket,
    SkillCount,
    SkillGap,
    SkillGapResponse,
)
from app.services import matching_service
from app.services.matching_service import CandidateContext
from app.services.profile_service import is_matchable
from app.utils.skills import category_of, expand_skills, related_skills

_MAX_GAPS = 15


def skill_gaps(
    db: Session, user: User, retriever: JobRetriever, settings: Settings, category: str = ""
) -> SkillGapResponse:
    """Compare the profile with the demands of the recommended jobs."""
    context = matching_service.require_context(db, user, retriever, settings)
    retriever.sync(db)
    jobs = [r.job for r in recommendation_repository.list_all(db, user.id, category)]

    required_by: dict[str, list[Job]] = defaultdict(list)
    preferred_by: dict[str, list[Job]] = defaultdict(list)
    for job in jobs:  # best match first, so examples are the most relevant jobs
        for skill in job.required_skills:
            required_by[skill].append(job)
        for skill in job.preferred_skills:
            preferred_by[skill].append(job)
    demanded = required_by.keys() | preferred_by.keys()
    proven = context.features.proven_skills

    possessed = [
        PossessedSkill(
            skill=skill,
            category=category_of(skill),
            demanded_in=len(required_by.get(skill, [])) + len(preferred_by.get(skill, [])),
            demonstrated=skill in context.features.demonstrated_skills,
        )
        for skill in dict.fromkeys([*context.profile.skills, *(demanded & proven.keys())])
    ]
    possessed.sort(key=lambda item: (-item.demanded_in, item.skill))

    gains = _score_gains(context, jobs, demanded - proven.keys())
    gaps = [
        _gap(skill, required_by.get(skill, []), preferred_by.get(skill, []), gain, proven)
        for skill, gain in gains.items()
    ]
    missing_required = sorted(
        (gap for gap in gaps if gap.required_in),
        key=lambda gap: (-gap.required_in, -gap.average_score_gain, gap.skill),
    )
    missing_preferred = sorted(
        (gap for gap in gaps if not gap.required_in),
        key=lambda gap: (-gap.preferred_in, -gap.average_score_gain, gap.skill),
    )
    opportunities = sorted(gaps, key=lambda gap: (-gap.average_score_gain, gap.skill))

    totals: dict[str, list[str]] = defaultdict(list)
    for skill in demanded:
        totals[category_of(skill)].append(skill)
    coverage = [
        CategoryCoverage(
            category=name, demanded=len(skills), possessed=sum(skill in proven for skill in skills)
        )
        for name, skills in totals.items()
    ]
    return SkillGapResponse(
        jobs_analysed=len(jobs),
        possessed=possessed,
        missing_required=missing_required[:_MAX_GAPS],
        missing_preferred=missing_preferred[:_MAX_GAPS],
        top_opportunities=[gap for gap in opportunities if gap.average_score_gain > 0][:6],
        coverage=sorted(coverage, key=lambda item: (-item.demanded, item.category)),
        profile_suggestions=_profile_suggestions(context, possessed),
    )


def _score_gains(context: CandidateContext, jobs: list[Job], missing: set[str]) -> dict[str, float]:
    """Re-score the jobs as if each missing skill were on the profile.

    Only the skill components change; the semantic part is left as it is, so the
    numbers show the direct effect of the skill and slightly understate the total.
    """
    signals = {job.id: context.signals(job.id) for job in jobs}
    baseline = {job.id: context.score(job).score for job in jobs}
    gains = {}
    for skill in missing:
        features = CandidateFeatures.from_profile(context.profile, extra_skills=(skill,))
        gained = expand_skills([skill]).keys()
        affected = gained | {other for name in gained for other in related_skills(name)}
        total = sum(
            score_match(features, job, signals[job.id], context.weights).score - baseline[job.id]
            for job in jobs
            if affected & {*job.required_skills, *job.preferred_skills}
        )
        gains[skill] = round(total / len(jobs), 2)
    return gains


def _gap(
    skill: str, required: list[Job], preferred: list[Job], gain: float, proven: dict[str, str]
) -> SkillGap:
    related = sorted(related_skills(skill) & proven.keys())
    demand = []
    if required:
        demand.append(f"required by {_jobs(len(required))}")
    if preferred:
        demand.append(f"preferred by {_jobs(len(preferred))}")
    text = f"{skill} is {' and '.join(demand)} among your recommendations."
    if related:
        text += (
            f" You already know {related[0]}, so focus on what differs: rebuild one of your "
            f"{related[0]} projects with {skill}."
        )
    else:
        text += (
            f" If you have used {skill}, add it to your profile with the context you used it in. "
            f"Otherwise, build a small project with it, for example modelled on the "
            f"{(required or preferred)[0].title} role."
        )
    examples = list({job.id: job for job in [*required, *preferred]}.values())[:3]
    return SkillGap(
        skill=skill,
        category=category_of(skill),
        required_in=len(required),
        preferred_in=len(preferred),
        related_skills=related,
        average_score_gain=gain,
        recommendation=text,
        example_jobs=[JobSummary.model_validate(job) for job in examples],
    )


def _jobs(count: int) -> str:
    return "1 job" if count == 1 else f"{count} jobs"


def _profile_suggestions(context: CandidateContext, possessed: list[PossessedSkill]) -> list[str]:
    """Improvements to how the profile presents what the candidate already has."""
    profile = context.profile
    suggestions = []
    listed_only = [s.skill for s in possessed if s.demanded_in and not s.demonstrated][:4]
    if listed_only:
        suggestions.append(
            f"Your recommended jobs ask for {', '.join(listed_only)}. You have "
            f"{'this skill' if len(listed_only) == 1 else 'these skills'}, but your experience "
            "and projects do not mention them. Add a bullet that shows how you used them."
        )
    if profile.experience and not any(
        character.isdigit() for job in profile.experience for character in job["description"]
    ):
        suggestions.append(
            "None of your experience entries contains a number. Add measurable results, such as "
            "time saved, users served or volume handled."
        )
    if not profile.projects and profile.years_experience < 2:
        suggestions.append(
            "You have little work experience and no projects listed. Add one or two projects "
            "that use the skills your recommended jobs ask for."
        )
    if not profile.summary:
        suggestions.append(
            "Your profile has no summary. Two sentences on your focus and target role also "
            "improve semantic matching."
        )
    if not profile.preferred_locations:
        suggestions.append("Set preferred locations so that they count towards your match scores.")
    return suggestions


def dashboard(
    db: Session, user: User, retriever: JobRetriever, settings: Settings
) -> DashboardResponse:
    recommendations = recommendation_repository.list_all(db, user.id)
    matches = [MatchResult.model_validate(r.match) for r in recommendations]
    profile = users.get_profile(db, user.id)
    has_profile = profile is not None and is_matchable(profile)
    total_jobs, synthetic_jobs = job_repository.count_visible(db, user.id)
    latest = recommendations[0] if recommendations else None

    matched: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    for match in matches:
        matched.update(s.skill for s in match.skills if s.status == "matched")
        missing.update(s.skill for s in match.skills if s.status != "matched")
    return DashboardResponse(
        total_jobs=total_jobs,
        synthetic_jobs=synthetic_jobs,
        recommended_jobs=len(recommendations),
        average_score=round(sum(r.score for r in recommendations) / len(recommendations), 1)
        if recommendations
        else None,
        has_profile=has_profile,
        is_stale=matching_service.is_stale(db, user, latest, retriever, settings),
        generated_at=latest.created_at if latest else None,
        experience_level=profile.experience_level if profile and has_profile else None,
        top_matched_skills=_top(matched),
        top_missing_skills=_top(missing),
        by_category=_by_category(recommendations),
        score_distribution=_distribution(recommendations),
        recent_matches=[matching_service.to_item(r) for r in recommendations[:5]],
    )


def _top(counter: Counter[str], limit: int = 8) -> list[SkillCount]:
    ordered = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
    return [SkillCount(skill=skill, count=count) for skill, count in ordered[:limit]]


def _by_category(recommendations: list[Recommendation]) -> list[CategorySummary]:
    scores: dict[str, list[float]] = defaultdict(list)
    for recommendation in recommendations:
        scores[recommendation.job.category].append(recommendation.score)
    summaries = [
        CategorySummary(category=name, count=len(v), average_score=round(sum(v) / len(v), 1))
        for name, v in scores.items()
    ]
    return sorted(summaries, key=lambda item: (-item.count, item.category))


def _distribution(recommendations: list[Recommendation]) -> list[ScoreBucket]:
    buckets = []
    for low in range(0, 100, 10):
        high = low + 10
        count = sum(low <= r.score < high or (high == 100 == r.score) for r in recommendations)
        buckets.append(ScoreBucket(label=f"{low}-{high}", count=count))
    # Leave out the empty range below the lowest score.
    first = next((i for i, bucket in enumerate(buckets) if bucket.count), len(buckets))
    return buckets[first:]
