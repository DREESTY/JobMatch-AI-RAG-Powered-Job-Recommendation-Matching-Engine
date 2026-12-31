import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import text

from alembic import command
from app import cli, worker
from app.core import config
from app.core.config import BACKEND_DIR
from app.database import session as session_module
from app.database.migrations import upgrade_database
from app.database.session import Base, get_engine
from app.models import SyncRun, User
from app.rag import embeddings, retriever
from app.services import file_storage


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
        retriever.get_retriever, file_storage.get_storage,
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


def test_upgrade_keeps_existing_data(real_environment):
    """Version 0001 with a user, a job and a recommendation becomes the current schema."""
    alembic_config = Config()
    alembic_config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(alembic_config, "0001")
    now = "2026-01-02 03:04:05"
    with get_engine().begin() as connection:
        for statement in (
            "INSERT INTO users (id, email, name, password_hash, token_version, "
            f"ai_explanations_enabled, created_at) VALUES (1, 'a@b.c', 'A', 'x', 0, 1, '{now}')",
            "INSERT INTO jobs (id, owner_id, title, company, location, is_remote, category, "
            "description, required_skills, preferred_skills, experience_level, education_level, "
            "education_requirement, employment_type, source, source_url, is_synthetic, "
            "content_hash, created_at) VALUES "
            "(1, NULL, 'Demo', 'D (Demo)', 'Pune, India', 0, 'Other', 'd', '[]', '[]', 'mid', "
            f"'none', '', 'full_time', 'Synthetic demo data', NULL, 1, 'h1', '{now}'), "
            "(2, 1, 'Imported', 'C', 'Not specified', 1, 'Other', 'd', '[]', '[]', 'mid', "
            f"'none', '', 'full_time', 'Arbeitnow', 'https://example.com/1', 0, 'h2', '{now}')",
            "INSERT INTO recommendations (user_id, job_id, score, match, fingerprint, created_at) "
            f"VALUES (1, 1, 80, '{{}}', 'f', '{now}'), (1, 2, 70, '{{}}', 'f', '{now}')",
            "INSERT INTO match_explanations (user_id, job_id, cache_key, explanation, created_at) "
            f"VALUES (1, 1, 'k', '{{}}', '{now}'), (1, 2, 'k', '{{}}', '{now}')",
        ):
            connection.execute(text(statement))

    command.upgrade(alembic_config, "head")
    with get_engine().connect() as connection:
        rows = connection.execute(text("SELECT * FROM jobs ORDER BY id")).mappings().all()
        kept = connection.execute(text("SELECT job_id, rank_score FROM recommendations")).all()
        explained = connection.scalars(text("SELECT job_id FROM match_explanations")).all()
        assert connection.scalar(text("SELECT is_admin FROM users")) == 0
    # Only the synthetic job and what belongs to it are gone. In particular, rebuilding a
    # table must not cascade to the rest.
    [imported] = rows
    assert "is_demo" not in imported
    assert (kept, explained) == ([(2, 70)], [2])
    assert (imported["location"], imported["remote_status"]) == (None, "remote")
    assert imported["original_application_url"] == "https://example.com/1"
    assert imported["first_seen_at"] == imported["last_seen_at"]
    assert imported["last_verified_at"] is None
    assert imported["is_active"] == 1

    command.downgrade(alembic_config, "0001")
    with get_engine().connect() as connection:
        rows = connection.execute(text("SELECT * FROM jobs ORDER BY id")).mappings().all()
        assert connection.scalar(text("SELECT count(*) FROM recommendations")) == 1
    assert [(row["location"], row["is_remote"]) for row in rows] == [("Not specified", 1)]


def test_worker_gives_up_after_repeated_failures(tmp_path, monkeypatch):
    """Its supervisor then restarts it, instead of a loop that fails silently."""

    def broken(*_):
        raise RuntimeError("database is gone")

    monkeypatch.setattr(worker, "HEARTBEAT", tmp_path / "heartbeat")
    monkeypatch.setattr(worker, "POLL_SECONDS", 0)
    monkeypatch.setattr(worker.signal, "signal", lambda *_: None)
    monkeypatch.setattr(worker, "new_session", broken)
    assert worker.main() == 1
    assert not worker.HEARTBEAT.exists()


def test_command_line(real_environment, capsys, monkeypatch):
    assert cli.main(["sync", "--provider", "adzuna"]) == 0
    assert "Nothing to synchronise" in capsys.readouterr().out
    assert cli.main(["admin", "nobody@example.com"]) == 1
    with session_module.new_session() as db:
        db.add(User(email="a@b.c", name="A", password_hash="x"))
        db.commit()
    assert cli.main(["admin", "A@B.c"]) == 0
    with session_module.new_session() as db:
        assert db.query(User).one().is_admin
    assert cli.main(["admin", "a@b.c", "--revoke"]) == 0

    failed = SyncRun(provider="arbeitnow", status="failed", fetched=0, created=0, updated=0,
                     duplicates=0, deactivated=0, error="down")  # fmt: skip
    monkeypatch.setattr(cli, "run_due", lambda *_: [failed])
    assert cli.main(["sync", "--due"]) == 1  # a cron job reports the problem


def test_application_starts_without_invented_jobs(real_environment):
    from app.main import create_app

    with TestClient(create_app()) as client:
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["indexed_jobs"] == 0
        assert client.get("/api/jobs").json()["total"] == 0
        companies = client.get("/api/jobs/companies").json()
        assert len(companies) >= 100
        assert not any(company["status"] == "active" for company in companies)  # not checked yet
        paths = client.get("/api/openapi.json").json()["paths"]
        assert "/api/recommendations/{job_id}" in paths
        assert client.get("/api/docs").status_code == 200
