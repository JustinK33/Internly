"""The wire contract. Mirrors the posting fields of `Job` in Sources/Internly/Models.swift.

Field names and meanings match the Swift struct. Application data (stage, path, applied, ...)
is the app's and never appears here.
"""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer


def _iso(value: datetime) -> str:
    # Whole seconds with a Z suffix: what Swift's .iso8601 decoding strategy accepts.
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


Timestamp = Annotated[datetime, PlainSerializer(_iso, return_type=str)]


class Posting(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    company: str
    title: str
    link: str = ""  # apply URL
    posting: str = ""  # posting page URL
    req: str = ""  # requisition id
    source: str = ""  # board line, e.g. "greenhouse:figma:Figma"
    location: str = ""
    mode: str = ""  # Remote, Hybrid, Onsite or Unspecified
    session: str = ""  # e.g. "Summer 2027"
    pay: str = ""
    details: str = ""
    seen: Timestamp  # first time the service saw it
    opened: Timestamp | None = None  # date the employer published it, if known
    checked: Timestamp | None = None  # last time it was confirmed live
    employer_id: str | None = Field(default=None, alias="employerID")


class Item(BaseModel):
    """A posting plus service-only metadata that `Job` has no field for."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    job: Posting
    removed_at: Timestamp | None = Field(default=None, alias="removedAt")


class Jobs(BaseModel):
    version: int = 1
    jobs: list[Item] = []


class Health(BaseModel):
    status: str = "ok"
    version: str


class RunRequest(BaseModel):
    boards: list[str] | None = None  # `platform:slug:Company` lines. Default: the built-in list.


class RunStatus(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    status: Literal["running", "done", "failed"]
    done: int = 0  # boards finished
    total: int = 0
    checked: int = 0  # feed entries looked at
    jobs: int = 0  # eligible postings found
    failed: list[str] = []  # boards that could not be read
    error: str | None = None
    started_at: Timestamp = Field(alias="startedAt")
    finished_at: Timestamp | None = Field(default=None, alias="finishedAt")
