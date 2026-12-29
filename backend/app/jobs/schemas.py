"""Normalised exchange format between job providers and the catalogue."""

import ipaddress
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.utils.levels import EmploymentType, ExperienceLevel, RemoteStatus

SalaryPeriod = Literal["hour", "day", "week", "month", "year"]
Trigger = Literal["schedule", "manual", "search"]
# DIRECT_EMPLOYER  from the employer's board; the vacancy page is on the employer's website
# ATS_EMPLOYER     from the employer's board, hosted by its applicant tracking system
# JOB_AGGREGATOR   from a job board, even if its link leads on to the employer
SourceType = Literal["DIRECT_EMPLOYER", "ATS_EMPLOYER", "JOB_AGGREGATOR"]

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def safe_external_url(value: str) -> str:
    """Return the URL unchanged if a browser may open it, otherwise raise ValueError.

    Only public http(s) addresses pass: no scripts, embedded credentials or addresses
    inside a private network.
    """
    value = value.strip()
    if len(value) > 2000 or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        raise ValueError("malformed URL")
    parts = urlsplit(value)
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme not in {"http", "https"} or not host:
        raise ValueError("only http and https links are accepted")
    if parts.username is not None or parts.password is not None:
        raise ValueError("links must not contain credentials")
    try:
        public = ipaddress.ip_address(host).is_global
    except ValueError:
        public = "." in host and not host.endswith((".localhost", ".local", ".internal"))
    if not public:
        raise ValueError("the link does not point to a public address")
    return value


class ProviderJob(BaseModel):
    """A listing as stated by a provider. Unknown values stay None."""

    model_config = ConfigDict(extra="forbid")

    external_id: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    title: Line
    company: Line
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=30, max_length=30000)
    ]
    description_is_excerpt: bool = False
    application_url: str
    source_url: str
    location: str | None = None
    countries: list[str] = Field(default_factory=list)
    remote_status: RemoteStatus | None = None
    employment_type: EmploymentType | None = None
    experience_level: ExperienceLevel | None = None
    category_hint: str = ""
    salary_min: float | None = Field(default=None, gt=0)
    salary_max: float | None = Field(default=None, gt=0)
    salary_currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    salary_period: SalaryPeriod | None = None
    salary_text: Annotated[str, StringConstraints(max_length=200)] | None = None
    published_at: datetime | None = None
    # True when the provider only publishes when the listing was last changed.
    date_is_update: bool = False
    expires_at: datetime | None = None
    source_type: SourceType = "JOB_AGGREGATOR"
    ats_provider: str | None = None
    board: str | None = None
    careers_url: str | None = None
    department: Annotated[str, StringConstraints(max_length=200)] | None = None

    @field_validator("*", mode="before")
    @classmethod
    def _without_nul(cls, value: object) -> object:
        # PostgreSQL cannot store NUL characters.
        return value.replace("\x00", "") if isinstance(value, str) else value

    @field_validator("application_url", "source_url")
    @classmethod
    def _safe_url(cls, value: str) -> str:
        return safe_external_url(value)

    @field_validator("published_at", "expires_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    @field_validator("published_at")
    @classmethod
    def _plausible_date(cls, value: datetime | None) -> datetime | None:
        # A date in the future or before online job boards is a mistake, so it is unknown.
        if value is None or value.year < 2005 or value > datetime.now(UTC) + timedelta(days=1):
            return None
        return value


class ProviderQuery(BaseModel):
    """A live search, reduced to what providers understand."""

    keywords: str = ""
    country: str | None = None
    city: str | None = None
    internship: bool = False
    entry_level: bool = False
    remote: bool = False

    def label(self) -> str:
        flags = [
            self.keywords.lower(),
            self.city or "",
            self.country or "",
            "internship" if self.internship else "",
            "entry level" if self.entry_level else "",
            "remote" if self.remote else "",
        ]
        return " · ".join(flag for flag in flags if flag)[:200]
