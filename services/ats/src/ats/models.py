"""The wire format. The app's ATS.swift decodes it, see contract/."""

from pydantic import Base64Bytes, BaseModel, ConfigDict, Field

MAX_RESUME = 8 * 1024 * 1024  # characters of base64, about 6 MB of file
MAX_TEXT = 100_000


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(max_length=300)
    resume: Base64Bytes = Field(max_length=MAX_RESUME)
    description: str = Field(max_length=MAX_TEXT)
    # From your profile. Evidence that you have a skill, it does not count for the score.
    experience: str = Field(default="", max_length=MAX_TEXT)


class Part(BaseModel):
    score: int
    max: int


class Result(BaseModel):
    # None when there is nothing fair to score, and `reason` says why.
    score: int | None = None
    reason: str = ""
    keywords: Part | None = None
    formatting: Part | None = None
    content: Part | None = None
    matched: list[str] = []  # keywords of the posting that the resume has
    missing: list[str] = []
    evidenced: list[str] = []  # keywords found in the resume or in your experience
    fixes: list[str] = []


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=2000)


class Description(BaseModel):
    description: str = ""
    reason: str = ""
