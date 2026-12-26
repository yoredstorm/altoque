from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DownloadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str | None = Field(default=None, min_length=1, max_length=4096)
    urls: list[str] | None = None
    mode: Literal["auto", "compact", "audio"] = "auto"
    retry_indices: list[Annotated[int, Field(ge=1, le=20)]] | None = Field(default=None, min_length=1, max_length=20)
    handoff: bool = False
    request_id: str | None = Field(default=None, min_length=8, max_length=80)
    browser_id: str | None = Field(default=None, min_length=8, max_length=80)

    @model_validator(mode="after")
    def require_url(self) -> "DownloadRequest":
        if not self.url and not self.urls:
            raise ValueError("url is required")
        return self


class JobResponse(BaseModel):
    id: str
    token: str


class ErrorResponse(BaseModel):
    error: str
    message: str
