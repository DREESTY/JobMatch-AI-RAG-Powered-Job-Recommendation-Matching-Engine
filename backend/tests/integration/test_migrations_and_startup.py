import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient

from app.core import config
from app.database import session as session_module
from app.database.migrations import upgrade_database
from app.database.session import Base, get_engine
from app.rag import embeddings, retriever


@pytest.fixture
def real_environment(tmp_path, monkeypatch):
    """The real startup path, with an empty database and storage folder."""
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'app.db').as_posix()}")
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hashing")
    monkeypatch.setenv("LLM_PROVIDER", "none")
    cached = (
        config.get_settings, session_module.get_engine, embeddings.get_embedding_service,
        retriever.get_retriever,
    )  # fmt: skip
    for function in cached:
        function.cache_clear()
    yield
    get_engine().dispose()
    for function in cached:
        function.cache_clear()


def test_migrations_match_the_models(real_environment):
    upgrade_database()
    with get_engine().connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []


def test_application_starts_seeds_and_serves(real_environment):
    from app.main import create_app

    with TestClient(create_app()) as client:
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["indexed_jobs"] >= 100
        paths = client.get("/api/openapi.json").json()["paths"]
        assert "/api/recommendations/{job_id}" in paths
        assert client.get("/api/docs").status_code == 200
