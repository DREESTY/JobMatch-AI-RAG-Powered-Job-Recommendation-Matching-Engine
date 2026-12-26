"""Job sources, synchronisation and catalogue statistics."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ProviderStatus = Literal[
    "operational",  # the last synchronisation succeeded
    "awaiting_configuration",  # credentials are missing
    "not_synchronised",  # ready, but never ran
    "failing",
    "disabled",
]


class JobSourceInfo(BaseModel):
    """Public information about a job provider."""

    key: str
    name: str
    homepage: str
    coverage: str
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
    """Counts of open, real jobs. Demo jobs are only counted in ``demo_jobs``."""

    active_jobs: int
    new_last_24_hours: int
    new_last_7_days: int
    remote_jobs: int
    demo_jobs: int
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


class SyncAccepted(BaseModel):
    started: list[str]
