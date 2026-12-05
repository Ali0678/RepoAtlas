from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateAnalysisRequest(BaseModel):
    repo_url: str = Field(min_length=1, max_length=512)


class AnalysisStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    analysis_id: UUID = Field(validation_alias="id")
    commit_sha: str
    status: str
    stage: str
    error: str | None


class AnalysisProgressEvent(BaseModel):
    analysis_id: UUID
    status: str
    stage: str
    percent: int | None = Field(ge=0, le=100)
    message: str
