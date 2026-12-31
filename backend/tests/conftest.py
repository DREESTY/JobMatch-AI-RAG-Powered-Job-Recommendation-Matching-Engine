import os

os.environ["ENVIRONMENT"] = "test"

import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_session_factory
from app.core import security
from app.core.config import Settings, get_settings
from app.core.rate_limit import (
    live_search_limiter,
    login_limiter,
    reset_address_limiter,
    reset_client_limiter,
    search_limiter,
    token_limiter,
)
from app.database.session import Base, build_engine, get_db
from app.llm.client import get_llm_client
from app.main import create_app
from app.rag.embeddings import build_embedding_service
from app.rag.retriever import JobRetriever, get_retriever
from app.services.file_storage import LocalStorage, get_storage
from tests.builders import JOBS_CSV, make_pdf

# Real password hashing is slow by design; the cheapest parameters keep tests quick.
security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
security._DUMMY_HASH = security._hasher.hash("timing-equaliser")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        jwt_secret="test-secret-that-is-long-enough-for-hs256",
        database_url=os.environ.get("TEST_DATABASE_URL")
        or f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        storage_dir=tmp_path / "storage",
        embedding_provider="hashing",
        min_recommendation_score=0,
        max_upload_mb=1,
        llm_provider="none",
    )


@pytest.fixture(scope="session")
def sqlite_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An empty database with all tables; copying it is faster than creating them."""
    path = tmp_path_factory.mktemp("database") / "template.db"
    engine = build_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(engine)
    engine.dispose()
    return path


@pytest.fixture
def session_factory(
    settings: Settings, sqlite_template: Path, tmp_path: Path
) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(settings.database_url)
    if engine.dialect.name == "sqlite":
        shutil.copy(sqlite_template, tmp_path / "test.db")
    else:  # a shared server given by TEST_DATABASE_URL
        Base.metadata.create_all(engine)
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        with engine.begin() as connection:
            connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as session:
        yield session


@pytest.fixture
def retriever(settings: Settings) -> JobRetriever:
    return JobRetriever(settings, build_embedding_service(settings))


@pytest.fixture
def app(settings, session_factory, retriever):
    application = create_app()

    def override_db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    application.dependency_overrides |= {
        get_settings: lambda: settings,
        get_db: override_db,
        get_session_factory: lambda: session_factory,
        get_retriever: lambda: retriever,
        get_llm_client: lambda: None,
        get_storage: lambda: LocalStorage(settings.upload_dir),
    }
    login_limiter._failures.clear()
    search_limiter.clear()
    live_search_limiter.clear()
    for limiter in (reset_address_limiter, reset_client_limiter, token_limiter):
        limiter.clear()
    return application


@pytest.fixture
def anonymous(app) -> TestClient:
    # Not entered as a context manager: startup would use the real database and model.
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def new_client(app) -> Callable[..., TestClient]:
    def create(email: str = "priya@example.com", name: str = "Priya Sharma") -> TestClient:
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/api/auth/register",
            json={"name": name, "email": email, "password": "correct-horse"},
        )
        assert response.status_code == 201, response.text
        return client

    return create


@pytest.fixture
def client(new_client) -> TestClient:
    return new_client()


def ingest_csv(client: TestClient, content: str = JOBS_CSV):
    return client.post("/api/jobs/ingest", files={"file": ("jobs.csv", content, "text/csv")})


def upload_resume(client: TestClient, content: bytes | None = None, name: str = "resume.pdf"):
    return client.post(
        "/api/resume/upload",
        files={"file": (name, make_pdf() if content is None else content, "application/pdf")},
    )


@pytest.fixture
def ready_client(client: TestClient) -> TestClient:
    """A user with a resume, five jobs and generated recommendations."""
    assert upload_resume(client).status_code == 200
    assert ingest_csv(client).json()["created"] == 5
    assert client.post("/api/recommendations/generate").status_code == 200
    return client
