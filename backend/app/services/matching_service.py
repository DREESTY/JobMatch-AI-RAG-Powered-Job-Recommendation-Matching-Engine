"""Score jobs for a candidate, store recommendations and explain matches."""

from collections.abc import Collection
from dataclasses import dataclass, field

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ProfileRequiredError
from app.llm.client import LLMClient
from app.models import (
    CandidateChunk,
    CandidateProfile,
    Job,
    MatchExplanation,
    Recommendation,
    User,
    utcnow,
)
from app.rag.documents import job_passages
from app.rag.embeddings import Vectors
from app.rag.priorities import may_recommend, priority_points
from app.rag.rag_pipeline import explain_match, find_evidence
from app.rag.ranking import (
    CandidateFeatures,
    SemanticSignals,
    score_match,
    semantic_similarity,
)
from app.rag.retriever import JobRetriever
from app.repositories import jobs as job_repository
from app.repositories import recommendations as recommendation_repository
from app.repositories import users
from app.schemas.jobs import JobDetail, JobSummary
from app.schemas.matching import (
    Evidence,
    Explanation,
    GenerateResponse,
    MatchAnalysis,
    MatchResult,
    RecommendationItem,
)
from app.schemas.ranking import RankingPriorities, RankingWeights
from app.services.profile_service import candidate_vectors, is_matchable
from app.utils.text import stable_hash

_PRACTICE_SECTIONS = {"experience", "projects"}
_NO_VECTORS = np.zeros((0, 0), dtype=np.float32)


def weights_for(user: User, settings: Settings) -> RankingWeights:
    if user.ranking_weights:
        return RankingWeights.model_validate(user.ranking_weights)
    return settings.ranking_weights


@dataclass
class CandidateContext:
    """Everything needed to score jobs for one candidate."""

    profile: CandidateProfile
    chunks: list[CandidateChunk]
    vectors: Vectors
    features: CandidateFeatures
    weights: RankingWeights
    priorities: RankingPriorities
    retriever: JobRetriever
    job_vectors: dict[int, Vectors] = field(default_factory=dict)

    def prepare(self, job_ids: Collection[int]) -> None:
        """Load the vectors of several jobs at once."""
        self.job_vectors |= self.retriever.job_vectors(job_ids)

    def signals(self, job_id: int) -> SemanticSignals:
        if job_id not in self.job_vectors:
            self.prepare([job_id])
        job_vectors = self.job_vectors.get(job_id, _NO_VECTORS)
        scale = self.retriever.embeddings.scale_similarity
        cosine = semantic_similarity(self.vectors, job_vectors)
        practice = [i for i, c in enumerate(self.chunks) if c.section in _PRACTICE_SECTIONS]
        relevance = (
            scale(semantic_similarity(self.vectors[practice], job_vectors)) if practice else None
        )
        return SemanticSignals(cosine=cosine, overall=scale(cosine), experience_relevance=relevance)

    def score(self, job: Job) -> MatchResult:
        match = score_match(self.features, job, self.signals(job.id), self.weights)
        match.priorities = priority_points(self.features, job, self.priorities, utcnow())
        return match


def load_context(
    db: Session, user: User, retriever: JobRetriever, settings: Settings
) -> CandidateContext | None:
    """The candidate's context, or None while the profile is empty."""
    profile = users.get_profile(db, user.id)
    if profile is None or not is_matchable(profile):
        return None
    chunks, vectors = candidate_vectors(db, profile, retriever.embeddings)
    return CandidateContext(
        profile=profile,
        chunks=chunks,
        vectors=vectors,
        features=CandidateFeatures.from_profile(profile),
        weights=weights_for(user, settings),
        priorities=settings.ranking_priorities,
        retriever=retriever,
    )


def require_context(
    db: Session, user: User, retriever: JobRetriever, settings: Settings
) -> CandidateContext:
    context = load_context(db, user, retriever, settings)
    if context is None:
        raise ProfileRequiredError("Upload a resume or fill in your profile first.")
    return context


def generate(
    db: Session, user: User, retriever: JobRetriever, settings: Settings
) -> GenerateResponse:
    """Retrieve candidate jobs with hybrid search, rank them and store the best.

    Jobs that the candidate cannot take are left out before the retrieval, so they do not
    use up places among the retrieved jobs.
    """
    context = require_context(db, user, retriever, settings)
    retriever.sync(db, wait=False)
    visible = _searchable(db, user, retriever, context.features)
    profile = context.profile
    keyword_query = " ".join([profile.headline, *profile.preferred_roles, *profile.skills])
    retrieved = retriever.retrieve(context.vectors, keyword_query, visible).fused

    jobs = job_repository.get_many(db, [job_id for job_id, _ in retrieved])
    context.prepare(jobs)
    scored = [(job, context.score(job)) for job in jobs.values()]
    scored = [pair for pair in scored if pair[1].score >= settings.min_recommendation_score]
    scored.sort(key=lambda pair: (-rank_score(pair[1]), pair[0].id))
    scored = scored[: settings.max_recommendations]

    generated_at = utcnow()
    fingerprint = _fingerprint(profile, context.weights, visible, retriever, settings)
    recommendation_repository.replace_all(
        db,
        user.id,
        [
            Recommendation(
                user_id=user.id,
                job_id=job.id,
                score=match.score,
                rank_score=rank_score(match),
                match=match.model_dump(mode="json"),
                fingerprint=fingerprint,
                created_at=generated_at,
            )
            for job, match in scored
        ],
    )
    db.commit()
    return GenerateResponse(
        generated=len(scored),
        jobs_considered=len(retrieved),
        top_score=max((match.score for _, match in scored), default=None),
        generated_at=generated_at,
    )


def rank_score(match: MatchResult) -> float:
    return round(match.score + sum(part.points for part in match.priorities), 1)


def _searchable(
    db: Session, user: User, retriever: JobRetriever, features: CandidateFeatures
) -> dict[int, str]:
    """Indexed open jobs that the candidate can take. Own imports always count."""
    return retriever.indexed(
        {
            job.id: job.content_hash
            for job in job_repository.visible_facts(db, user.id)
            if job.owner_id is not None or may_recommend(features, job)
        }
    )


def _fingerprint(
    profile: CandidateProfile,
    weights: RankingWeights,
    visible: dict[int, str],
    retriever: JobRetriever,
    settings: Settings,
) -> str:
    return stable_hash(
        [
            profile.content_hash,
            weights.model_dump(),
            settings.ranking_priorities.model_dump(),
            sorted(visible.items()),
            retriever.embeddings.name,
        ]
    )


def is_stale(
    db: Session,
    user: User,
    latest: Recommendation | None,
    retriever: JobRetriever,
    settings: Settings,
) -> bool:
    profile = users.get_profile(db, user.id)
    if latest is None or profile is None:
        return False
    visible = _searchable(db, user, retriever, CandidateFeatures.from_profile(profile))
    current = _fingerprint(profile, weights_for(user, settings), visible, retriever, settings)
    return current != latest.fingerprint


def to_item(recommendation: Recommendation) -> RecommendationItem:
    match = MatchResult.model_validate(recommendation.match)
    return RecommendationItem(
        job=JobSummary.model_validate(recommendation.job),
        score=match.score,
        rank_score=recommendation.rank_score,
        priorities=match.priorities,
        skill_match_percent=match.skill_match_percent,
        experience_compatibility=match.experience_compatibility,
        matched_skills=[s.skill for s in match.skills if s.status == "matched"],
        missing_skills=[
            s.skill for s in match.skills if s.status != "matched" and s.importance == "required"
        ],
        created_at=recommendation.created_at,
    )


def analyse(
    db: Session,
    user: User,
    job: Job,
    retriever: JobRetriever,
    settings: Settings,
    llm: LLMClient | None,
    *,
    use_llm: bool,
    refresh: bool = False,
) -> MatchAnalysis:
    """Full analysis of one job. Cached AI explanations are reused when still valid."""
    context = require_context(db, user, retriever, settings)
    # Only a job that is not indexed yet is worth waiting for.
    retriever.sync(db, wait=not retriever.indexed({job.id: job.content_hash}), job_id=job.id)
    match = context.score(job)
    evidence = find_evidence(
        [(chunk.section, chunk.text) for chunk in context.chunks],
        job_passages(job),
        retriever.embeddings,
    )
    active_llm = llm if user.ai_explanations_enabled else None
    explanation = _explanation(
        db, user, job, context, match, evidence, active_llm, use_llm=use_llm, refresh=refresh
    )
    detail = JobDetail.model_validate(job)
    detail.is_owner = job.owner_id == user.id
    return MatchAnalysis(
        job=detail,
        match=match,
        evidence=evidence,
        explanation=explanation,
        llm_available=active_llm is not None,
    )


def _explanation(
    db: Session,
    user: User,
    job: Job,
    context: CandidateContext,
    match: MatchResult,
    evidence: list[Evidence],
    llm: LLMClient | None,
    *,
    use_llm: bool,
    refresh: bool,
) -> Explanation:
    if llm is None:
        return explain_match(context.profile, job, match, evidence, None)
    cache_key = stable_hash(
        [
            context.profile.content_hash,
            job.content_hash,
            context.weights.model_dump(),
            llm.model_name,
        ]
    )
    cached = recommendation_repository.get_explanation(db, user.id, job.id)
    if cached and cached.cache_key == cache_key and not (use_llm and refresh):
        return Explanation.model_validate(cached.explanation)
    explanation = explain_match(context.profile, job, match, evidence, llm if use_llm else None)
    if explanation.generated_by == "llm":
        row = cached or MatchExplanation(user_id=user.id, job_id=job.id)
        row.cache_key = cache_key
        row.explanation = explanation.model_dump(mode="json")
        row.created_at = utcnow()
        db.add(row)
        db.commit()
    return explanation
