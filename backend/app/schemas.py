from pydantic import BaseModel, ConfigDict, Field


class DownloadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)


class ErrorResponse(BaseModel):
    error: str
    message: str
