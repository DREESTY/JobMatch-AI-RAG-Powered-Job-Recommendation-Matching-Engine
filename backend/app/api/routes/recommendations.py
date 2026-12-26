from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import Field

from app.api.deps import CurrentUser, DbDep, LLMDep, RetrieverDep, SettingsDep
from app.repositories import recommendations as recommendation_repository
from app.schemas.jobs import JobFilters
from app.schemas.matching import GenerateResponse, MatchAnalysis, RecommendationPage
from app.services import job_service, matching_service

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])


class RecommendationQuery(JobFilters):
    min_score: float = Field(default=0, ge=0, le=100)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=12, ge=1, le=50)


@router.post("/generate")
def generate_recommendations(
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    demo: bool = False,
) -> GenerateResponse:
    """Run retrieval and ranking for your profile and replace the stored results.

    Uses open, real jobs. With `demo`, it uses the synthetic demo jobs instead.
    """
    return matching_service.generate(db, user, retriever, settings, demo=demo)


@router.get("")
def list_recommendations(
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    query: Annotated[RecommendationQuery, Query()],
) -> RecommendationPage:
    rows, total = recommendation_repository.list_page(
        db, user.id, query, query.min_score, query.page, query.page_size
    )
    latest = recommendation_repository.latest(db, user.id, demo=query.demo)
    return RecommendationPage(
        items=[matching_service.to_item(row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
        generated_at=latest.created_at if latest else None,
        is_stale=matching_service.is_stale(db, user, latest, retriever, settings),
    )


@router.get("/{job_id}")
def get_recommendation(
    job_id: int,
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    llm: LLMDep,
) -> MatchAnalysis:
    """Detailed analysis of any visible job. Never calls the LLM, so it is always fast."""
    job = job_service.get_job(db, job_id, user.id)
    return matching_service.analyse(db, user, job, retriever, settings, llm, use_llm=False)
