from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    field_validator,
    model_validator,
)

from app.jobs.eligibility import RemoteScope
from app.jobs.schemas import SourceType
from app.schemas.profile import RequiredLine, SkillName
from app.utils.levels import EducationLevel, EmploymentType, ExperienceLevel, RemoteStatus

JobSort = Literal["relevance", "priority", "newest", "title", "company"]

_http_url = TypeAdapter(AnyHttpUrl)


class JobCreate(BaseModel):
    """A job as entered manually or read from a CSV row.

    Fields left out are derived from the title and description during preprocessing.
    """

    model_config = ConfigDict(extra="forbid")

    title: RequiredLine
    company: RequiredLine
    location: RequiredLine
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=30, max_length=30000)
    ]
    required_skills: list[SkillName] = Field(default_factory=list, max_length=60)
    preferred_skills: list[SkillName] = Field(default_factory=list, max_length=60)
    min_years: float | None = Field(default=None, ge=0, le=50)
    max_years: float | None = Field(default=None, ge=0, le=50)
    experience_level: ExperienceLevel | None = None
    education_requirement: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=300)
    ] = ""
    employment_type: EmploymentType | None = None
    category: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    is_remote: bool | None = None
    remote_status: RemoteStatus | None = None
    source_url: Annotated[str, StringConstraints(max_length=1000)] | None = None

    @field_validator("source_url")
    @classmethod
    def _http_only(cls, value: str | None) -> str | None:
        # Rendered as a link, so schemes such as javascript: must not get through.
        if not value or not value.strip():
            return None
        return str(_http_url.validate_python(value.strip()))

    @model_validator(mode="after")
    def _year_range(self) -> "JobCreate":
        if (
            self.min_years is not None
            and self.max_years is not None
            and self.max_years < self.min_years
        ):
            raise ValueError("max_years must not be lower than min_years")
        return self


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    company: str
    location: str | None = Field(description="null if the source does not state one")
    countries: list[str]
    city_names: list[str] = Field(description="Indian cities that the location names")
    remote_status: RemoteStatus | None = Field(description="null if not stated")
    remote_scope: RemoteScope | None = Field(description="Who a remote job is open to")
    india_eligible: bool | None = Field(
        description="Whether people in India can take the job; null if the listing does not say"
    )
    category: str
    experience_level: ExperienceLevel | None
    employment_type: EmploymentType | None
    is_graduate_program: bool
    department: str | None
    min_years: float | None
    max_years: float | None
    required_skills: list[str]
    preferred_skills: list[str]
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    salary_period: str | None
    salary_text: str | None
    source_name: str
    source_type: SourceType | None = Field(description="null for jobs that a user added")
    ats_provider: str | None
    employer_careers_url: str | None
    external_job_id: str | None
    source_url: str | None
    original_application_url: str | None
    source_published_at: datetime | None = Field(
        description="Date stated by the source; null if it states none"
    )
    source_date_is_update: bool = Field(
        description="The source only publishes when the listing was last changed"
    )
    first_seen_at: datetime = Field(description="When this platform discovered the job")
    last_seen_at: datetime
    last_verified_at: datetime | None = Field(
        description="When a source last confirmed that the job is open"
    )
    expires_at: datetime | None
    is_active: bool
    link_status: Literal["ok", "broken"] | None


class JobListing(BaseModel):
    """One place where a job is advertised."""

    model_config = ConfigDict(from_attributes=True)

    source_name: str
    source_type: SourceType
    source_url: str
    application_url: str
    published_at: datetime | None
    date_is_update: bool
    last_verified_at: datetime
    is_active: bool


class JobDetail(JobSummary):
    description: str
    description_is_excerpt: bool
    inactive_reason: str | None
    sources: list[JobListing]
    education_level: EducationLevel
    education_requirement: str
    is_owner: bool = False


class JobFilters(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    company: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    category: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    experience_level: ExperienceLevel | None = None
    employment_type: EmploymentType | None = None
    remote_only: bool = False
    remote_status: RemoteStatus | None = None
    country: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    source: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    posted_within_days: int | None = Field(
        default=None, ge=1, le=365, description="Only jobs with a stated date in this period"
    )
    market: Literal["", "india", "in_india", "remote_india"] = Field(
        default="",
        description="india: in India, or remote and open to people in India; in_india: "
        "workplaces in India; remote_india: remote jobs open to people in India",
    )
    city: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    state: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    remote_scope: RemoteScope | None = None
    source_type: Literal["", "direct", "aggregator"] = ""
    early_career: bool = Field(
        default=False, description="Internships, graduate programmes, entry level and junior"
    )
    graduate_program: bool = False


class SearchFilters(JobFilters):
    """Filters plus what the search understood from the query."""

    levels: tuple[ExperienceLevel, ...] = ()


class JobPage(BaseModel):
    items: list[JobSummary]
    total: int
    page: int
    page_size: int


class JobFacets(BaseModel):
    categories: list[str]
    locations: list[str]
    countries: list[str]
    cities: list[str]
    states: list[str]
    sources: list[str]


class JobSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]
    filters: JobFilters = JobFilters()
    sort: JobSort = "relevance"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=12, ge=1, le=50)


class QueryInterpretation(BaseModel):
    """What the search understood from the natural-language query."""

    skills: list[str]
    experience_level: ExperienceLevel | None
    employment_type: EmploymentType | None
    location: str | None
    remote: bool
    graduate_program: bool = False
    # Set when nothing met every inferred constraint and some of them were dropped.
    relaxation: str | None = None


class JobSearchHit(BaseModel):
    job: JobSummary
    relevance: float = Field(description="Relevance relative to the best hit, 0-100")
    matched_query_skills: list[str]
    match_score: float | None = Field(description="Profile match score, if a profile exists")


class JobSearchResponse(BaseModel):
    items: list[JobSearchHit]
    total: int
    page: int
    page_size: int
    interpretation: QueryInterpretation


class RowError(BaseModel):
    row: int
    message: str


class IngestResponse(BaseModel):
    created: int
    duplicates: int
    errors: list[RowError]
    indexed_jobs: int
