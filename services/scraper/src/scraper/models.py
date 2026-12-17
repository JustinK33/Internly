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
    boards: list[str] | None = None  # `platform:slug:Company` lines. Default: the stored list.
    force: bool = False  # also scan boards that are cooling down after repeated failures


class RunStatus(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    status: Literal["running", "done", "failed", "offline"]  # offline: no run was made
    done: int = 0  # boards finished
    total: int = 0
    checked: int = 0  # feed entries looked at
    jobs: int = 0  # eligible postings found
    failed: list[str] = []  # boards that could not be read
    incomplete: list[str] = []  # boards read, but with postings that could not be checked
    skipped: list[str] = []  # boards left out because they keep failing
    new: int = 0  # postings seen for the first time
    removed: int = 0  # postings that left a board that was read successfully
    first_scan: bool = Field(default=False, alias="firstScan")  # nothing was stored before
    error: str | None = None
    started_at: Timestamp = Field(alias="startedAt")
    finished_at: Timestamp | None = Field(default=None, alias="finishedAt")


class Status(BaseModel):
    """What the app needs to know between scans, cheap to ask for."""

    model_config = ConfigDict(populate_by_name=True)

    running: bool
    done: int = 0  # boards finished in the run that is going
    total: int = 0
    offline: bool = False  # the last attempt found no network, nothing was scanned or changed
    last_run: RunStatus | None = Field(default=None, alias="lastRun")
    last_success_at: Timestamp | None = Field(default=None, alias="lastSuccessAt")
    simplify_last_ok: Timestamp | None = Field(default=None, alias="simplifyLastOk")


class Source(BaseModel):
    """A board on the list, with how its last reads went."""

    model_config = ConfigDict(populate_by_name=True)

    line: str  # `platform:slug:Company`
    jobs: int = 0  # postings currently on it
    last_ok: Timestamp | None = Field(default=None, alias="lastOk")
    last_error: str | None = Field(default=None, alias="lastError")
    last_error_at: Timestamp | None = Field(default=None, alias="lastErrorAt")
    failures: int = 0  # reads in a row that failed or were incomplete
    incomplete: int = 0  # postings the last read could not check
    # When the board is tried again after repeated failures. In the past means it is being tried.
    skipped_until: Timestamp | None = Field(default=None, alias="skippedUntil")
    # Part of the service, not on the editable list: the app reads it but never sends it back.
    built_in: bool = Field(default=False, alias="builtIn")


class Stats(BaseModel):
    """Counters since the service started, for finding out why scans are slow or failing."""

    model_config = ConfigDict(populate_by_name=True)

    version: int = 1
    uptime_seconds: float = Field(alias="uptimeSeconds")
    hosts: dict[str, dict[str, int]]  # per host: requests, retries, throttled, timeouts, ...
    last_run: RunStatus | None = Field(default=None, alias="lastRun")


class Sources(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    version: int = 1
    sources: list[Source] = []
    # True while the list is still the built-in default. A client that has its own list sends it
    # then, and leaves a list that someone customized here alone.
    is_default: bool = Field(default=False, alias="isDefault")


class SourcesRequest(BaseModel):
    boards: list[str]
