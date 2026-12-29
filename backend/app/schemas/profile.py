from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.utils.levels import EducationLevel, EmploymentType, ExperienceLevel

Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
RequiredLine = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
SkillName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class EducationItem(BaseModel):
    degree: Line = ""
    institution: Line = ""
    level: EducationLevel = "none"
    year: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""


# Only professional experience counts towards years of experience.
ExperienceKind = Literal["professional", "internship", "research", "academic"]
Confidence = Literal["high", "medium", "low"]


class ExperienceItem(BaseModel):
    kind: ExperienceKind = "professional"
    title: Line = ""
    company: Line = ""
    period: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    description: LongText = ""


class ProjectItem(BaseModel):
    name: Line = ""
    description: LongText = ""


class ProfileContent(BaseModel):
    """Fields that can be extracted from a resume and corrected by the user."""

    headline: Line = ""
    summary: LongText = ""
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    skills: list[SkillName] = Field(default_factory=list, max_length=150)
    education: list[EducationItem] = Field(default_factory=list, max_length=15)
    experience: list[ExperienceItem] = Field(default_factory=list, max_length=30)
    projects: list[ProjectItem] = Field(default_factory=list, max_length=30)
    certifications: list[RequiredLine] = Field(default_factory=list, max_length=40)
    years_experience: float = Field(default=0, ge=0, le=60)
    experience_level: ExperienceLevel = "entry"


class ProfileUpdate(ProfileContent):
    model_config = ConfigDict(extra="forbid")

    preferred_roles: list[RequiredLine] = Field(default_factory=list, max_length=15)
    preferred_locations: list[RequiredLine] = Field(default_factory=list, max_length=15)
    open_to_remote: bool = True
    preferred_job_types: list[EmploymentType] = Field(default_factory=list, max_length=5)
    strict_experience: bool = Field(
        default=False, description="Recommend only jobs whose stated level and type fit"
    )


class ExperienceSummary(BaseModel):
    """Time covered by dated entries, by kind. Overlapping entries count once."""

    professional_months: int = 0
    internship_months: int = 0
    research_months: int = 0


class ProfileResponse(ProfileUpdate):
    model_config = ConfigDict(from_attributes=True, extra="ignore")

    name: str
    email: str
    skills_by_category: dict[str, list[str]]
    resume_filename: str | None
    resume_uploaded_at: datetime | None
    updated_at: datetime
    experience_summary: ExperienceSummary
    extraction_confidence: dict[str, Confidence] = Field(
        description="Reliability of each extracted section; empty once you saved the profile"
    )
    # False until the profile holds something that jobs can be matched against.
    is_matchable: bool


class ExtractedProfile(ProfileContent):
    """Extractor output: profile content plus contact details found in the resume."""

    name: str = ""
    email: str = ""
    confidence: dict[str, Confidence] = Field(default_factory=dict)


class ResumeUploadResponse(BaseModel):
    profile: ProfileResponse
    detected_sections: list[str]
    warnings: list[str]
