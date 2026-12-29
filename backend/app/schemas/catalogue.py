"""Job sources, synchronisation and catalogue statistics."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.jobs.schemas import SourceType

ProviderStatus = Literal[
    "operational",  # the last synchronisation succeeded
    "awaiting_configuration",  # credentials are missing
    "not_synchronised",  # ready, but never ran
    "failing",
    "disabled",
]


BoardStatus = Literal["unverified", "active", "not_found", "failing", "watchlist"]


class JobSourceInfo(BaseModel):
    """Public information about a job provider."""

    key: str
    name: str
    homepage: str
    coverage: str
    source_type: SourceType
    status: ProviderStatus
    supports_live_search: bool
    active_jobs: int
    last_success_at: datetime | None


class SyncStatus(BaseModel):
    running: bool
    last_success_at: datetime | None
    active_jobs: int
    sources: list[JobSourceInfo]


class NamedCount(BaseModel):
    name: str
    count: int


class CatalogueStatistics(BaseModel):
    """Counts of open jobs in the shared catalogue."""

    active_jobs: int
    new_last_24_hours: int
    new_last_7_days: int
    remote_jobs: int
    in_india_jobs: int = Field(description="Workplace in India")
    remote_india_jobs: int = Field(description="Remote and stated to be open to people in India")
    remote_unknown_jobs: int = Field(description="Remote without a statement on who can apply")
    direct_employer_jobs: int
    aggregator_jobs: int
    early_career_jobs: int
    employers: int = Field(description="Employers whose own job board is read")
    last_success_at: datetime | None
    by_city: list[NamedCount]
    by_employment_type: list[NamedCount]
    by_category: list[NamedCount]
    by_country: list[NamedCount]
    by_source: list[NamedCount]


class LiveSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class LiveSearchSource(BaseModel):
    name: str
    status: Literal["searched", "recently_searched", "failed", "unavailable"]
    found: int = 0
    new: int = 0


class LiveSearchResponse(BaseModel):
    sources: list[LiveSearchSource]
    found: int
    new: int


class SyncRunInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    trigger: str
    query: str | None
    status: Literal["running", "success", "partial", "failed"]
    started_at: datetime
    finished_at: datetime | None
    requests: int
    fetched: int
    created: int
    updated: int
    unchanged: int
    duplicates: int
    invalid: int
    deactivated: int
    error_kind: str | None
    error: str | None


class SyncRunPage(BaseModel):
    items: list[SyncRunInfo]
    total: int
    page: int
    page_size: int


class ProviderAdminInfo(JobSourceInfo):
    enabled: bool
    configured: bool
    missing_settings: list[str] = Field(description="Names of unset variables, never values")
    documentation: str
    terms: str
    sync_interval_hours: float
    running: bool
    overdue: bool = Field(description="No worker or cron job has synchronised it in time")
    next_sync_at: datetime | None
    consecutive_failures: int
    inactive_jobs: int
    last_run: SyncRunInfo | None


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class SyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Annotated[str, StringConstraints(max_length=30)] | None = Field(
        default=None, description="Provider key; all usable providers if omitted"
    )
    only_due: bool = Field(default=False, description="Skip providers that are not due yet")


class CompanyInfo(BaseModel):
    """An employer in the directory, for everyone."""

    model_config = ConfigDict(from_attributes=True)

    company: str
    careers_url: str
    ats: str | None = Field(description="null if the employer has no supported public board")
    sector: str
    note: str
    status: BoardStatus
    relevant_jobs: int


class CompanyBoardInfo(CompanyInfo):
    id: int
    identifier: str | None
    enabled: bool
    error: str | None
    published_jobs: int
    verified_at: datetime | None
    last_checked_at: datetime | None


class CompanyBoardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    ats: Annotated[str, StringConstraints(max_length=30)]
    identifier: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    careers_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    sector: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""


class SyncAccepted(BaseModel):
    started: list[str]
