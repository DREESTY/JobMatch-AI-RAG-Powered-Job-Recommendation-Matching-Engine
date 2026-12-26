import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import admin, analysis, auth, health, jobs, recommendations, resume
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.database.migrations import upgrade_database
from app.database.session import new_session
from app.rag.indexer import index_updates
from app.rag.retriever import get_retriever
from app.services.job_service import seed_demo_jobs

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    upgrade_database()
    retriever = get_retriever()  # loads the embedding model, so the first request is fast
    with new_session() as db:
        if settings.seed_demo_jobs:
            seed_demo_jobs(db, retriever)
    logger.info("Ready with %s", retriever.embeddings.name)
    with index_updates(retriever, new_session):
        yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="JobMatch AI",
        version="1.0.0",
        description="Hybrid retrieval, transparent ranking and grounded explanations for "
        "matching candidates with jobs.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    register_error_handlers(app)
    api = APIRouter(prefix="/api")
    for router in (
        health.router,
        auth.router,
        auth.account_router,
        resume.router,
        jobs.router,
        recommendations.router,
        analysis.router,
        admin.router,
    ):
        api.include_router(router)
    app.include_router(api)
    return app


app = create_app()
