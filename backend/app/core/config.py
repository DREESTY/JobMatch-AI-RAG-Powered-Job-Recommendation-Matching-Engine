"""Application settings, loaded from environment variables or a `.env` file."""

import logging
import re
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.schemas.ranking import RankingPriorities, RankingWeights

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        env_ignore_empty=True,
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    jwt_secret: SecretStr | None = None
    access_token_expire_minutes: int = Field(default=1440, gt=0)
    cookie_secure: bool = False
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    database_url: str = ""
    storage_dir: Path = Path("storage")
    max_upload_mb: int = Field(default=5, gt=0, le=50)

    # Resumes go to a private bucket at Supabase if both are set, otherwise to storage_dir.
    supabase_url: str = ""
    supabase_secret_key: SecretStr | None = None
    resume_bucket: str = Field(default="resumes", pattern=r"^[a-z0-9-]+$")

    # Account emails. Without a key, a development server writes them to storage/outbox.
    app_base_url: str = "http://localhost:3000"
    resend_api_key: SecretStr | None = None
    email_from: str = ""

    # Sign-in with Google. Without credentials, email and password work as they are.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = ""

    embedding_provider: Literal["sentence-transformers", "onnx", "hashing"] = (
        "sentence-transformers"
    )
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # For "onnx": the folder of the model files (default: in storage_dir) and processor threads.
    embedding_onnx_dir: Path | None = None
    embedding_threads: int = Field(default=1, ge=1, le=64)
    # "database" keeps the search indexes in PostgreSQL (with pgvector) instead of in memory.
    index_backend: Literal["files", "database"] = "files"

    hybrid_strategy: Literal["rrf", "weighted"] = "rrf"
    semantic_weight: float = Field(default=0.6, ge=0)
    keyword_weight: float = Field(default=0.4, ge=0)
    rrf_k: int = Field(default=60, gt=0)
    retrieval_candidates: int = Field(default=100, gt=0)
    max_recommendations: int = Field(default=50, gt=0)
    min_recommendation_score: float = Field(default=50, ge=0, le=100)
    ranking_weights: RankingWeights = RankingWeights()
    ranking_priorities: RankingPriorities = RankingPriorities()

    llm_provider: str = "google_genai"
    llm_model: str = "gemini-3.8-flash"
    # Answers when the first model is overloaded, out of quota or gone. "none" switches it off.
    llm_fallback_model: str = ""
    gemini_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)

    # Real job discovery. Providers without credentials work as they are.
    job_sync_enabled: bool = True
    job_sync_countries: Annotated[list[str], NoDecode] = ["IN"]
    job_sync_queries: Annotated[list[str], NoDecode] = [
        "software engineer",
        "software engineer intern",
        "graduate engineer trainee",
        "junior developer",
        "python developer",
        "frontend developer",
        "data analyst",
        "data scientist",
        "machine learning",
        "devops engineer",
    ]
    job_sync_max_pages: int = Field(default=3, ge=1, le=20)
    job_request_timeout_seconds: float = Field(default=30, gt=0, le=120)
    job_max_retries: int = Field(default=3, ge=0, le=6)
    # Jobs that no source has confirmed for this long are hidden.
    job_stale_days: int = Field(default=21, ge=1)
    # Hidden jobs are deleted after this time.
    job_retention_days: int = Field(default=30, ge=1)
    job_live_search_enabled: bool = True
    # Looks for application links that no longer work, a few per minute.
    job_link_checks_enabled: bool = True
    # Lets an external scheduler start a synchronisation without a user account.
    job_sync_token: SecretStr | None = None
    adzuna_app_id: SecretStr | None = None
    adzuna_app_key: SecretStr | None = None
    jooble_api_key: SecretStr | None = None
    jooble_domain: str = "in.jooble.org"
    jooble_location: str = "India"

    @field_validator("job_sync_queries", mode="before")
    @classmethod
    def _split_queries(cls, value: object) -> object:
        if isinstance(value, str):
            return [query.strip() for query in value.split(",") if query.strip()]
        return value

    @field_validator("job_sync_countries", mode="before")
    @classmethod
    def _split_countries(cls, value: object) -> object:
        codes = value.split(",") if isinstance(value, str) else value
        if isinstance(codes, list):
            codes = [str(code).strip().upper() for code in codes if str(code).strip()]
            if not codes or any(not re.fullmatch(r"[A-Z]{2}", code) for code in codes):
                raise ValueError("must list two-letter country codes, e.g. IN,GB")
        return codes

    @field_validator("app_base_url")
    @classmethod
    def _web_address(cls, value: str) -> str:
        if not re.fullmatch(r"https?://[^\s/?#@]+/?", value):
            raise ValueError("must be the address of the website, e.g. https://jobs.example.com")
        return value.rstrip("/")

    @field_validator("supabase_url")
    @classmethod
    def _project_address(cls, value: str) -> str:
        # The secret key is sent there, so nothing but a plain HTTPS address is accepted.
        if value and not re.fullmatch(r"https://[a-z0-9.-]+/?", value):
            raise ValueError("must be the project address, e.g. https://abc.supabase.co")
        return value.rstrip("/")

    @field_validator("google_redirect_uri")
    @classmethod
    def _callback_address(cls, value: str) -> str:
        if value and not re.fullmatch(r"https?://[^\s/?#@]+/api/auth/google/callback", value):
            raise ValueError("must end with /api/auth/google/callback and have no query")
        return value

    @field_validator("jooble_domain")
    @classmethod
    def _official_domain(cls, value: str) -> str:
        # The key is part of the request path, so it must not go to another host.
        if not re.fullmatch(r"([a-z]{2}\.)?jooble\.org", value):
            raise ValueError("must be jooble.org or a regional domain such as in.jooble.org")
        return value

    @field_validator("job_sync_token")
    @classmethod
    def _long_token(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("must have at least 32 characters")
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def _normalise_database_url(cls, value: str) -> str:
        # Render and Railway hand out postgres:// URLs; SQLAlchemy needs the driver name.
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value[len(prefix) :]
        return value

    @model_validator(mode="after")
    def _finalise(self) -> "Settings":
        if not self.storage_dir.is_absolute():
            self.storage_dir = BACKEND_DIR / self.storage_dir
        if not self.database_url:
            if self.environment == "production":
                raise ValueError("DATABASE_URL must be set in production")
            self.database_url = f"sqlite:///{(self.storage_dir / 'jobmatch.db').as_posix()}"
        if self.index_backend == "database" and self.database_url.startswith("sqlite"):
            raise ValueError("INDEX_BACKEND=database needs PostgreSQL")
        if bool(self.supabase_url) != (self.supabase_secret_key is not None):
            raise ValueError("SUPABASE_URL and SUPABASE_SECRET_KEY must be set together")
        if self.jwt_secret is None:
            if self.environment == "production":
                raise ValueError("JWT_SECRET must be set in production")
            logger.warning("JWT_SECRET is not set: sessions will not survive a restart")
            self.jwt_secret = SecretStr(secrets.token_urlsafe(48))
        elif self.environment == "production" and len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters in production")
        return self

    @property
    def upload_dir(self) -> Path:
        return self.storage_dir / "uploads"

    @property
    def onnx_dir(self) -> Path:
        return self.embedding_onnx_dir or self.storage_dir / "models"

    @property
    def index_dir(self) -> Path:
        return self.storage_dir / "index"

    @property
    def email_configured(self) -> bool:
        return self.resend_api_key is not None and bool(self.email_from)

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id) and self.google_client_secret is not None

    @property
    def google_callback_url(self) -> str:
        """On the address of the website, which passes /api on, so that cookies are first-party."""
        return self.google_redirect_uri or f"{self.app_base_url}/api/auth/google/callback"

    @property
    def llm_backup(self) -> str | None:
        """The second model, if there is one."""
        default = "gemini-3.5-flash-lite" if self.llm_provider == "google_genai" else "none"
        model = self.llm_fallback_model or default
        return None if model in {"none", self.llm_model} else model

    @property
    def llm_configured(self) -> bool:
        """Gemini needs a key here; other providers read their own environment variables."""
        if self.llm_provider == "none":
            return False
        return self.llm_provider != "google_genai" or self.gemini_api_key is not None


@lru_cache
def get_settings() -> Settings:
    return Settings()
