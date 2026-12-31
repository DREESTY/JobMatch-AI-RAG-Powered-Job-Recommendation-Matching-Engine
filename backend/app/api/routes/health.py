from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.api.deps import DbDep, RetrieverDep, SettingsDep

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    status: str
    embedding_model: str
    semantic_embeddings: bool
    indexed_jobs: int
    indexed_passages: int
    llm_configured: bool
    email_configured: bool


@router.get("/health")
def health(
    response: Response, db: DbDep, retriever: RetrieverDep, settings: SettingsDep
) -> HealthResponse:
    """Readiness check. Database failures are reported as 503 by the error handlers."""
    db.execute(text("SELECT 1"))
    jobs, passages = retriever.size()
    response.headers["Cache-Control"] = "no-store"
    return HealthResponse(
        status="ok",
        embedding_model=retriever.embeddings.name,
        semantic_embeddings=retriever.embeddings.is_semantic,
        indexed_jobs=jobs,
        indexed_passages=passages,
        llm_configured=settings.llm_configured,
        email_configured=settings.email_configured,
    )
