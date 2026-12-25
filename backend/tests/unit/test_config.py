import pytest
from pydantic import ValidationError

from app.core.config import Settings

SECRET = "s" * 40


def test_production_requires_secret_and_database():
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(_env_file=None, environment="production", jwt_secret=SECRET)
    with pytest.raises(ValidationError, match="JWT_SECRET must be set"):
        Settings(_env_file=None, environment="production", database_url="postgresql://db/x")
    with pytest.raises(ValidationError, match="at least 32"):
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql://db/x",
            jwt_secret="short",
        )


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_hosted_database_urls_get_the_driver(scheme):
    settings = Settings(_env_file=None, jwt_secret=SECRET, database_url=f"{scheme}://u:p@h/db")
    assert settings.database_url == "postgresql+psycopg://u:p@h/db"


def test_lists_and_weights_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example/, https://b.example")
    monkeypatch.setenv("RANKING_WEIGHTS", '{"semantic": 0.9}')
    settings = Settings(_env_file=None, jwt_secret=SECRET)
    assert settings.cors_origins == ["https://a.example", "https://b.example"]
    assert settings.ranking_weights.semantic == 0.9
    assert settings.ranking_weights.required_skills == 0.30
