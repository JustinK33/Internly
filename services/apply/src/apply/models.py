"""The wire format. The app's Apply.swift sends and decodes it, see contract/."""

from typing import Literal

from pydantic import Base64Bytes, BaseModel, ConfigDict, Field

MAX_FILE = 8 * 1024 * 1024  # characters of base64, about 6 MB of file

Status = Literal[
    "queued", "filling", "needs_you", "ready", "countdown", "submitted", "failed", "cancelled"
]
FINISHED: tuple[Status, ...] = ("submitted", "failed", "cancelled")


class Job(BaseModel):
    url: str = Field(max_length=2000)
    source: str = ""  # "greenhouse:acme", for postings shown on a company's own site
    company: str = ""
    title: str = ""
    pay: str = ""


class Upload(BaseModel):
    filename: str = Field(max_length=300)
    data: Base64Bytes = Field(max_length=MAX_FILE)


class Answer(BaseModel):
    question: str = Field(max_length=2000)
    answer: str = Field(max_length=20_000)


class Profile(BaseModel):
    """The parts of the app's profile a form can ask for. Others are ignored."""

    fields: dict[str, str] = {}
    experience: list[dict[str, str]] = []
    education: list[dict[str, str]] = []


class Settings(BaseModel):
    """The app's AutofillSettings, with the same careful defaults."""

    mode: Literal["review", "submit"] = "review"
    paused: bool = False
    submitSites: list[str] = []
    unlockedSites: list[str] = []
    countdown: int = Field(default=10, ge=0, le=600)
    dailyLimit: int = Field(default=5, ge=0, le=100)
    holdGenerated: bool = True
    minScore: int = Field(default=60, ge=0, le=100)
    unknownRequired: Literal["ask", "cancel"] = "ask"
    unknownOptional: Literal["blank", "ask"] = "blank"
    essays: Literal["leave", "saved"] = "leave"
    demographics: Literal["mine", "decline", "blank"] = "mine"
    replacePrefill: bool = True
    heardFrom: str = ""
    previousEmployee: Literal["ask", "no"] = "ask"
    salaryRange: Literal["low", "midpoint", "high"] = "midpoint"
    salaryNoRange: Literal["target", "ask"] = "target"
    belowMinimum: Literal["pause", "minimum"] = "pause"
    coverLetter: Literal["required", "always", "never"] = "required"
    waitMinutes: int = Field(default=30, ge=1, le=240)
    keepBrowserOpen: bool = True  # keep the tab open after it is submitted
    keepCookies: bool = True


class ApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job: Job
    profile: Profile
    answers: list[Answer] = []
    resume: Upload | None = None
    coverLetter: Upload | None = None
    settings: Settings = Settings()
    score: int | None = None  # the resume score, for the auto submit threshold


class FormField(BaseModel):
    label: str
    value: str = ""
    state: Literal["filled", "unknown", "skipped"] = "unknown"
    required: bool = False
    source: str = ""  # profile, saved, setting, salary or file
    free_text: bool = False


class Application(BaseModel):
    id: str
    status: Status
    site: str = ""
    company: str = ""
    title: str = ""
    message: str = ""
    fields: list[FormField] = []
    blockers: list[str] = []  # why it was not submitted automatically
    submitInSeconds: int | None = None
    auto: bool = False  # submitted without you pressing the button
    learned: list[Answer] = []  # what you typed into questions it could not answer
    canFill: bool = False  # you sign in and open the form, then ask for each page to be filled
