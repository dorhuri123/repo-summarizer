import re

from pydantic import BaseModel, Field, field_validator


class SummarizeRequest(BaseModel):
    github_url: str = Field(
        ..., description="URL of a public GitHub repository"
    )

    @field_validator("github_url")
    @classmethod
    def validate_github_url(cls, v: str) -> str:
        pattern = r"^https?://github\.com/[\w.\-]+/[\w.\-]+/?$"
        if not re.match(pattern, v.strip()):
            raise ValueError(
                "Invalid GitHub repository URL. "
                "Expected format: https://github.com/owner/repo"
            )
        return v.strip().rstrip("/")


class SummarizeResponse(BaseModel):
    summary: str
    technologies: list[str]
    structure: str


class ErrorResponse(BaseModel):
    status: str = "error"
    message: str
