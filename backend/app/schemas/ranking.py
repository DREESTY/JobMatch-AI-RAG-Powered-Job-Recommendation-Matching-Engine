from pydantic import BaseModel, ConfigDict, Field, model_validator


class RankingWeights(BaseModel):
    """Relative importance of each ranking component.

    Values do not need to sum to one; the ranker normalises over the components
    that apply to a given candidate/job pair.
    """

    model_config = ConfigDict(extra="forbid")

    semantic: float = Field(default=0.30, ge=0, le=1)
    required_skills: float = Field(default=0.30, ge=0, le=1)
    preferred_skills: float = Field(default=0.08, ge=0, le=1)
    experience: float = Field(default=0.12, ge=0, le=1)
    education: float = Field(default=0.06, ge=0, le=1)
    location: float = Field(default=0.06, ge=0, le=1)
    level: float = Field(default=0.08, ge=0, le=1)

    @model_validator(mode="after")
    def _some_weight(self) -> "RankingWeights":
        if self.semantic + self.required_skills <= 0:
            raise ValueError("At least one of semantic or required_skills must be above zero")
        return self


class RankingPriorities(BaseModel):
    """Points added to the match score to decide the order of recommendations.

    They are shown separately and never change the match score itself.
    """

    model_config = ConfigDict(extra="forbid")

    india_location: float = Field(default=10, ge=0, le=30)
    experience_level: float = Field(default=8, ge=0, le=30)
    employer_source: float = Field(default=4, ge=0, le=30)
    freshness: float = Field(default=3, ge=0, le=30)
