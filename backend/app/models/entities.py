"""Database schema."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.database.session import Base


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC datetimes on every backend (SQLite drops the offset)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


def utcnow() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    # Null for accounts that only sign in with Google.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    # Google's permanent identifier of the connected account. Email addresses can change hands.
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True)
    # Bumped on password change so that previously issued tokens stop working.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    # Granted on the server with `python -m app.cli admin EMAIL`; never through the API.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # Null until the address is confirmed. Accounts work either way.
    email_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ai_explanations_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Per-user override of RANKING_WEIGHTS; null means "use the server defaults".
    ranking_weights: Mapped[dict[str, float] | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    profile: Mapped["CandidateProfile | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def has_password(self) -> bool:
        return self.password_hash is not None

    @property
    def google_connected(self) -> bool:
        return self.google_sub is not None


class AccountToken(Base):
    """A single-use link that was sent by email. Only the hash of its token is stored."""

    __tablename__ = "account_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # The address it was sent to. A changed address makes the link worthless.
    email: Mapped[str] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class CandidateProfile(Base):
    __tablename__ = "candidate_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    headline: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    education: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    experience: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    projects: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    certifications: Mapped[list[str]] = mapped_column(JSON, default=list)
    years_experience: Mapped[float] = mapped_column(Float, default=0)
    experience_level: Mapped[str] = mapped_column(String(20), default="entry")
    preferred_roles: Mapped[list[str]] = mapped_column(JSON, default=list)
    preferred_locations: Mapped[list[str]] = mapped_column(JSON, default=list)
    open_to_remote: Mapped[bool] = mapped_column(Boolean, default=True)
    # Kinds of employment the candidate wants; empty means any.
    preferred_job_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Recommend only jobs whose stated experience fits.
    strict_experience: Mapped[bool] = mapped_column(Boolean, default=False)
    # How reliable each extracted section is, until the user saves the profile.
    extraction_confidence: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    # Changes whenever matching-relevant content changes; used to detect stale results.
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    resume_filename: Mapped[str | None] = mapped_column(String(255))
    resume_path: Mapped[str | None] = mapped_column(String(255))
    resume_text: Mapped[str | None] = mapped_column(Text)
    resume_uploaded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    user: Mapped[User] = relationship(back_populates="profile")
    chunks: Mapped[list["CandidateChunk"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="CandidateChunk.position"
    )


class CandidateChunk(Base):
    """A passage of the candidate profile together with its embedding."""

    __tablename__ = "candidate_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(30))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[bytes] = mapped_column(LargeBinary)  # float32, L2-normalised
    embedding_model: Mapped[str] = mapped_column(String(200))


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Null: shared catalogue. Otherwise the job is visible to its owner only.
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    company: Mapped[str] = mapped_column(String(200))
    # Null means that the source does not say; it does not mean remote.
    location: Mapped[str | None] = mapped_column(String(200))
    # Countries open to candidates, separated by ", ".
    country: Mapped[str | None] = mapped_column(Text)
    # Indian cities and states that the location names, separated by ", ".
    cities: Mapped[str | None] = mapped_column(Text)
    states: Mapped[str | None] = mapped_column(Text)
    remote_status: Mapped[str | None] = mapped_column(String(10), index=True)
    # Who a remote job is open to; see app.jobs.eligibility.
    remote_scope: Mapped[str | None] = mapped_column(String(10))
    # Whether people in India can take the job. Null: the listing does not say.
    india_eligible: Mapped[bool | None] = mapped_column(Boolean, index=True)
    category: Mapped[str] = mapped_column(String(60), index=True)
    description: Mapped[str] = mapped_column(Text)
    required_skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    preferred_skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    min_years: Mapped[float | None] = mapped_column(Float)
    max_years: Mapped[float | None] = mapped_column(Float)
    experience_level: Mapped[str | None] = mapped_column(String(20), index=True)
    education_level: Mapped[str] = mapped_column(String(20), default="none")
    education_requirement: Mapped[str] = mapped_column(String(300), default="")
    employment_type: Mapped[str | None] = mapped_column(String(20), index=True)
    is_graduate_program: Mapped[bool] = mapped_column(Boolean, default=False)
    department: Mapped[str | None] = mapped_column(String(200))
    # Pay as stated by the source, never estimated. Some sources only publish free text.
    salary_min: Mapped[float | None] = mapped_column(Float)
    salary_max: Mapped[float | None] = mapped_column(Float)
    salary_currency: Mapped[str | None] = mapped_column(String(3))
    salary_period: Mapped[str | None] = mapped_column(String(10))
    salary_text: Mapped[str | None] = mapped_column(String(200))
    # Some sources only provide the beginning of the description.
    description_is_excerpt: Mapped[bool] = mapped_column(Boolean, default=False)

    # Where the job comes from. For provider jobs these mirror the primary JobSource.
    source_name: Mapped[str] = mapped_column(String(40), index=True)
    # DIRECT_EMPLOYER, ATS_EMPLOYER or JOB_AGGREGATOR. Null for jobs that a user added.
    source_type: Mapped[str | None] = mapped_column(String(20), index=True)
    ats_provider: Mapped[str | None] = mapped_column(String(30))
    employer_careers_url: Mapped[str | None] = mapped_column(String(2000))
    external_job_id: Mapped[str | None] = mapped_column(String(255))
    source_url: Mapped[str | None] = mapped_column(String(2000))
    original_application_url: Mapped[str | None] = mapped_column(String(2000))
    source_published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)
    # Some sources only publish the date of the last change.
    source_date_is_update: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # When a source last confirmed the vacancy; null for jobs without a live source.
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    inactive_reason: Mapped[str | None] = mapped_column(String(20))
    inactive_since: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # "broken" after repeated 404 answers, "ok" after a good one; null if never checked.
    link_status: Mapped[str | None] = mapped_column(String(10))
    link_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    link_failures: Mapped[int] = mapped_column(Integer, default=0)
    # Version of the derivation rules that filled place, eligibility and level.
    rules_version: Mapped[int] = mapped_column(Integer, default=0)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    # Normalised company and title, to find the same vacancy at another source.
    dedupe_key: Mapped[str | None] = mapped_column(String(64), index=True)

    sources: Mapped[list["JobSource"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="JobSource.id",
    )

    @property
    def is_remote(self) -> bool:
        return self.remote_status == "remote"

    @property
    def countries(self) -> list[str]:
        return self.country.split(", ") if self.country else []

    @property
    def city_names(self) -> list[str]:
        return self.cities.split(", ") if self.cities else []

    @property
    def is_direct(self) -> bool:
        return is_employer_source(self.source_type)


def is_employer_source(source_type: str | None) -> bool:
    return source_type in {"DIRECT_EMPLOYER", "ATS_EMPLOYER"}


class JobSource(Base):
    """One listing of a job at a provider. A job found at several providers has several."""

    __tablename__ = "job_sources"
    __table_args__ = (UniqueConstraint("provider", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(30))
    external_id: Mapped[str] = mapped_column(String(255))
    source_name: Mapped[str] = mapped_column(String(40))
    source_type: Mapped[str] = mapped_column(String(20), default="JOB_AGGREGATOR")
    # Identifier of the company board that lists it; null for aggregators.
    board: Mapped[str | None] = mapped_column(String(100), index=True)
    careers_url: Mapped[str | None] = mapped_column(String(2000))
    source_url: Mapped[str] = mapped_column(String(2000))
    application_url: Mapped[str] = mapped_column(String(2000))
    # The application URL without tracking parameters.
    canonical_url: Mapped[str] = mapped_column(String(2000), index=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    date_is_update: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    payload_hash: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_verified_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # When the provider was last asked about this listing, whatever the answer.
    last_checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    inactive_reason: Mapped[str | None] = mapped_column(String(20))

    job: Mapped[Job] = relationship(back_populates="sources")


class CompanyBoard(Base):
    """An employer in the directory, with the public job board of its ATS if it has one."""

    __tablename__ = "company_boards"
    __table_args__ = (UniqueConstraint("ats", "identifier"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company: Mapped[str] = mapped_column(String(200), unique=True)
    careers_url: Mapped[str] = mapped_column(String(2000))
    # Both null for employers on the watchlist, which have no supported public board.
    ats: Mapped[str | None] = mapped_column(String(30))
    identifier: Mapped[str | None] = mapped_column(String(100))
    sector: Mapped[str] = mapped_column(String(60), default="")
    note: Mapped[str] = mapped_column(String(300), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # unverified, active, not_found, failing or watchlist
    status: Mapped[str] = mapped_column(String(20), default="unverified")
    error: Mapped[str | None] = mapped_column(String(300))
    # Published vacancies on the board, and those of them relevant to this catalogue.
    published_jobs: Mapped[int] = mapped_column(Integer, default=0)
    relevant_jobs: Mapped[int] = mapped_column(Integer, default=0)
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ProviderState(Base):
    """Synchronisation state. Kept in the database so that restarts lose nothing."""

    __tablename__ = "provider_states"

    provider: Mapped[str] = mapped_column(String(30), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Set while a synchronisation runs. An abandoned lease expires.
    locked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)


class SyncRun(Base):
    """Log of one synchronisation or live search at one provider."""

    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(30), index=True)
    trigger: Mapped[str] = mapped_column(String(10))
    # Normalised search words of a live search. Never linked to a user.
    query: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="running")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    # Listings that were merged into a job from another source or a repost.
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    invalid: Mapped[int] = mapped_column(Integer, default=0)
    deactivated: Mapped[int] = mapped_column(Integer, default=0)
    error_kind: Mapped[str | None] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(String(500))


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float)
    # The match score plus the priority points that decide the order.
    rank_score: Mapped[float] = mapped_column(Float)
    # Serialised app.schemas.matching.MatchResult
    match: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Fingerprint of the profile, weights and job set the run was computed from.
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    job: Mapped[Job] = relationship()


class MatchExplanation(Base):
    """Cached LLM explanation, valid while profile and job content stay the same."""

    __tablename__ = "match_explanations"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    cache_key: Mapped[str] = mapped_column(String(64))
    explanation: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
