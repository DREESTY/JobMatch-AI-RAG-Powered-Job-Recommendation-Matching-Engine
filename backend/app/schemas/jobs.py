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

from app.schemas.profile import RequiredLine, SkillName
from app.utils.levels import EducationLevel, EmploymentType, ExperienceLevel

JobSort = Literal["relevance", "newest", "title", "company"]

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
    location: str
    is_remote: bool
    category: str
    experience_level: ExperienceLevel
    employment_type: EmploymentType
    min_years: float | None
    max_years: float | None
    required_skills: list[str]
    preferred_skills: list[str]
    source: str
    source_url: str | None
    is_synthetic: bool
    created_at: datetime


class JobDetail(JobSummary):
    description: str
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


class JobPage(BaseModel):
    items: list[JobSummary]
    total: int
    page: int
    page_size: int


class JobFacets(BaseModel):
    categories: list[str]
    locations: list[str]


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
    # True when the inferred constraints matched nothing and were dropped.
    relaxed: bool = False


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


class ExternalIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    limit: int = Field(default=20, ge=1, le=50)
