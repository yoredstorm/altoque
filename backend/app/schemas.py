from pydantic import BaseModel, ConfigDict, Field, model_validator


class DownloadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str | None = Field(default=None, min_length=1, max_length=4096)
    urls: list[str] | None = None

    @model_validator(mode="after")
    def require_url(self) -> "DownloadRequest":
        if not self.url and not self.urls:
            raise ValueError("url is required")
        return self


class JobResponse(BaseModel):
    id: str


class ErrorResponse(BaseModel):
    error: str
    message: str
