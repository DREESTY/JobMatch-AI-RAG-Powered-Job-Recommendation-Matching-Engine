from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbDep, LLMDep, RetrieverDep, SettingsDep
from app.schemas.matching import DashboardResponse, MatchAnalysis, MatchRequest, SkillGapResponse
from app.services import analysis_service, job_service, matching_service

router = APIRouter(prefix="/analysis", tags=["Analysis"])


@router.get("/dashboard")
def get_dashboard(
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    demo: bool = False,
) -> DashboardResponse:
    return analysis_service.dashboard(db, user, retriever, settings, demo=demo)


@router.get("/skill-gaps")
def get_skill_gaps(
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    category: Annotated[str, Query(max_length=60)] = "",
    demo: bool = False,
) -> SkillGapResponse:
    """Compare your skills with those demanded by your recommended jobs."""
    return analysis_service.skill_gaps(db, user, retriever, settings, category, demo=demo)


@router.post("/match")
def analyse_match(
    data: MatchRequest,
    user: CurrentUser,
    db: DbDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    llm: LLMDep,
) -> MatchAnalysis:
    """Analyse a job, with an AI explanation if a provider is configured and enabled."""
    job = job_service.get_job(db, data.job_id, user.id)
    return matching_service.analyse(
        db, user, job, retriever, settings, llm, use_llm=data.use_llm, refresh=data.refresh
    )
