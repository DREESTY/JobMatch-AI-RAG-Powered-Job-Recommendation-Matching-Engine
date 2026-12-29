from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.catalogue import CatalogueStatistics
from app.schemas.jobs import JobDetail, JobSummary
from app.schemas.ranking import RankingPriorities, RankingWeights
from app.utils.levels import ExperienceLevel


class ScoreComponent(BaseModel):
    key: str
    label: str
    score: float = Field(ge=0, le=100)
    weight: float = Field(description="Share of the overall score after normalisation, 0-1")
    detail: str


class SkillMatch(BaseModel):
    skill: str
    status: Literal["matched", "related", "missing"]
    importance: Literal["required", "preferred"]
    # The candidate skill that proves (or is related to) this one.
    via: str | None = None
    # False when a matched skill is listed but never mentioned in experience or projects.
    demonstrated: bool = False


class Evidence(BaseModel):
    """A resume passage next to the job passage it is most similar to."""

    resume_section: str
    resume_text: str
    job_text: str
    similarity: float = Field(description="Cosine similarity; not a probability")


class PriorityPoint(BaseModel):
    """A reason why a recommendation is listed earlier. Not part of the match score."""

    key: str
    label: str
    points: float
    maximum: float
    detail: str


class MatchResult(BaseModel):
    score: float = Field(ge=0, le=100)
    components: list[ScoreComponent]
    skills: list[SkillMatch]
    skill_match_percent: float | None = Field(
        description="Share of required skills matched; null if the job lists none"
    )
    experience_compatibility: Literal["strong", "partial", "weak", "not_specified"]
    experience_detail: str
    education_compatibility: Literal["meets", "below", "not_specified"]
    education_detail: str
    semantic_similarity: float
    priorities: list[PriorityPoint] = Field(
        default_factory=list, description="Points that decide the order, on top of the score"
    )


class RecommendationItem(BaseModel):
    job: JobSummary
    score: float
    rank_score: float = Field(description="Match score plus priority points; decides the order")
    priorities: list[PriorityPoint]
    skill_match_percent: float | None
    experience_compatibility: str
    matched_skills: list[str]
    missing_skills: list[str]
    created_at: datetime


class RecommendationPage(BaseModel):
    items: list[RecommendationItem]
    total: int
    page: int
    page_size: int
    generated_at: datetime | None
    is_stale: bool = Field(description="Profile, weights or jobs changed since generation")


class GenerateResponse(BaseModel):
    generated: int
    jobs_considered: int
    top_score: float | None
    generated_at: datetime


class ExplanationEvidence(BaseModel):
    source: Literal["resume", "job"]
    quote: str


class ExplanationContent(BaseModel):
    """The structure requested from the LLM and produced by the fallback."""

    summary: str = Field(description="2-3 sentences on the overall fit, addressed to the candidate")
    strengths: list[str] = Field(description="Why the candidate matches, most important first")
    concerns: list[str] = Field(description="Gaps or risks a recruiter would notice")
    suggestions: list[str] = Field(description="Concrete ways to improve this application")
    evidence: list[ExplanationEvidence] = Field(
        description="Short verbatim quotes from the resume or job text that support the points"
    )


class Explanation(ExplanationContent):
    generated_by: Literal["llm", "rules"]
    model: str | None = None
    # Why a requested LLM explanation was not used.
    notice: str | None = None


class MatchAnalysis(BaseModel):
    job: JobDetail
    match: MatchResult
    evidence: list[Evidence]
    explanation: Explanation
    llm_available: bool


class MatchRequest(BaseModel):
    job_id: int
    use_llm: bool = True
    refresh: bool = Field(default=False, description="Ignore a cached explanation")


class SkillGap(BaseModel):
    skill: str
    category: str
    required_in: int
    preferred_in: int
    related_skills: list[str] = Field(description="Related skills the candidate already has")
    average_score_gain: float = Field(
        description="Mean change in match score over the analysed jobs if the skill were added"
    )
    recommendation: str
    example_jobs: list[JobSummary]


class PossessedSkill(BaseModel):
    skill: str
    category: str
    demanded_in: int
    demonstrated: bool


class CategoryCoverage(BaseModel):
    category: str
    demanded: int
    possessed: int


class SkillGapResponse(BaseModel):
    jobs_analysed: int
    possessed: list[PossessedSkill]
    missing_required: list[SkillGap]
    missing_preferred: list[SkillGap]
    top_opportunities: list[SkillGap]
    coverage: list[CategoryCoverage]
    profile_suggestions: list[str]


class SkillCount(BaseModel):
    skill: str
    count: int


class CategorySummary(BaseModel):
    category: str
    count: int
    average_score: float


class ScoreBucket(BaseModel):
    label: str
    count: int


class DashboardResponse(BaseModel):
    catalogue: CatalogueStatistics
    recommended_jobs: int = Field(description="Open jobs that match the profile")
    average_score: float | None
    has_profile: bool
    is_stale: bool
    generated_at: datetime | None
    experience_level: ExperienceLevel | None
    top_matched_skills: list[SkillCount]
    top_missing_skills: list[SkillCount]
    by_category: list[CategorySummary]
    score_distribution: list[ScoreBucket]
    recent_matches: list[RecommendationItem]


class UserSettings(BaseModel):
    ai_explanations_enabled: bool
    ranking_weights: RankingWeights
    uses_default_weights: bool
    ranking_priorities: RankingPriorities
    llm_available: bool
    llm_status: Literal["ready", "missing_key", "unusable", "switched_off"]
    llm_provider: str | None
    llm_model: str | None
    llm_setting: str | None = Field(description="Environment variable that is missing, if any")
