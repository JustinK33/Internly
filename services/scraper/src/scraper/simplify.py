"""The Simplify internship list, read as one more source next to the company boards.

SimplifyJobs publishes every listing it tracks as one JSON file, with the date each was posted and
its locations. Only the part this app wants is kept: active software, data and quant roles in the
US, open to Bachelor's students, for a term in the rolling year ahead (see `terms.py`, summer and
off-season alike). Age is not decided here. The store drops anything older than a week, for every
source alike.
"""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from scraper import rules
from scraper.ats import BoardResult
from scraper.fetch import FeedError, Http
from scraper.models import Posting
from scraper.terms import Term

LINE = "simplify:summer2027"
URL = (
    "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/"
    "dev/.github/scripts/listings.json"
)
CATEGORIES = {"Software", "AI/ML/Data", "Quant", "Software Engineering"}
DEGREES = {"Bachelor's", "Associate's"}  # a listing with none named is open to anyone

# Simplify's own category is loose (it files planning and retail roles under Software), so the
# title must also pass the boards' rules. Data analyst and web development titles are kept too.
_EXTRA = r"data (analy(st|tics)|scien)|web (dev|engineer)"
_NOT = r"\b(gis|geospatial)\b"  # mapping roles are not what this app is for

_STATES = (
    "alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|"
    "hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|"
    "michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|"
    "new mexico|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|"
    "south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|"
    "wisconsin|wyoming"
)
_ABROAD = (
    r"canada|\buk\b|united kingdom|india\b|australia|germany|ireland|denmark|europe|emea|apac|"
    r"london|toronto"
)


def us(location: str) -> bool:
    """The rules' US check, plus the short forms this list uses, like "LA" or a bare state name."""
    if rules.us(location):
        return True
    return not rules.has(_ABROAD, location) and rules.has(rf"\b({_STATES}|la|remote)\b", location)


@dataclass(frozen=True)
class Entry:
    """A kept listing with every term it names. Which of them count changes with the date, so
    that is decided each time the list is read."""

    posting: Posting
    terms: tuple[Term, ...]


def candidate(row: dict[str, Any]) -> Entry | None:
    """A list entry, or None if this app does not want it."""
    if row.get("active") is not True or row.get("is_visible") is False:
        return None
    if row.get("category") not in CATEGORIES:
        return None
    title_text = str(row.get("title") or "")
    if not rules.wanted(title_text, _EXTRA) or rules.has(_NOT, title_text):
        return None
    degrees = row.get("degrees") or []
    if degrees and not DEGREES.intersection(degrees):
        return None
    where = [loc for loc in row.get("locations") or [] if isinstance(loc, str) and us(loc)]
    posted, url = row.get("date_posted"), row.get("url")
    company, title = row.get("company_name"), row.get("title")
    if not (where and isinstance(posted, int)):
        return None
    if not (isinstance(url, str) and url.startswith("https://")):
        return None
    if not (
        isinstance(company, str) and company.strip() and isinstance(title, str) and title.strip()
    ):
        return None
    location = "; ".join(where)
    opened = datetime.fromtimestamp(posted, UTC)
    terms = tuple(t for x in row.get("terms") or [] if isinstance(x, str) and (t := Term.parse(x)))
    posting = Posting(
        company=company.strip(),
        title=title.strip(),
        link=url,
        posting=url,
        req=str(row.get("id") or ""),
        source=LINE,
        location=location,
        mode="Remote" if rules.has("remote", location) else "Unspecified",
        seen=opened,  # the store replaces this with the time it first saw the posting
        opened=opened,
        checked=None,
    )
    return Entry(posting, terms)


def parse(body: bytes) -> list[Entry]:
    """Raises ValueError if the file is not a list of entries."""
    data = json.loads(body)
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValueError("not a list of listings")
    return [p for row in data if (p := candidate(row)) is not None]


class Feed:
    """Reads the list. Remembers the file's ETag and what it held, so an unchanged file is not
    downloaded again. Ageing out is decided by the store, so the kept postings are handed over
    every time."""

    def __init__(self) -> None:
        self.etag: str | None = None
        self.rows: list[Entry] = []

    async def read(self, http: Http, now: datetime) -> BoardResult:
        try:
            body, etag = await http.fetch_if_changed(URL, self.etag)
            if body is not None:
                self.rows = await asyncio.to_thread(parse, body)
                self.etag = etag
        except (FeedError, ValueError):
            return BoardResult(LINE, failed="Simplify list")
        return BoardResult(LINE, jobs=self.window(now), checked=len(self.rows), ok=True)

    def window(self, now: datetime) -> list[Posting]:
        """The kept listings that name a term in the window, tagged with the earliest such term."""
        jobs = []
        for entry in self.rows:
            coming = [t for t in entry.terms if t.upcoming(now)]
            if coming:
                session = str(min(coming, key=lambda t: t.starts))
                jobs.append(entry.posting.model_copy(update={"checked": now, "session": session}))
        return jobs
