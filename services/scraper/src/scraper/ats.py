"""Greenhouse, Lever and Ashby feeds, ported from `Scanner.board` and `Scanner.candidate`.

One module for all three: the platforms differ in the feed URL, the field names and one extra
request for Greenhouse, and the rest of the pipeline is shared.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

from scraper import dates, rules
from scraper.fetch import RETRY_STATUS, FeedError, Http
from scraper.models import Posting
from scraper.text import web

PLATFORMS = ("ashby", "greenhouse", "lever")
_CLOSED = (
    r"this (job|position|posting) (is no longer|has been closed)|"
    r"no longer accepting applications|job not found"
)


@dataclass
class Board:
    platform: str
    slug: str
    company: str
    line: str


@dataclass
class BoardResult:
    line: str
    jobs: list[Posting] = field(default_factory=list)
    checked: int = 0
    incomplete: int = 0  # postings that could not be checked, as opposed to found to be closed
    ok: bool = False
    skipped: bool = False  # not scanned: the board keeps failing and is cooling down
    failed: str | None = None  # what to show for a board that failed: its company, or the bad line


def parse_board(line: str) -> Board | None:
    """`platform:slug:Company`. Slugs are restricted because they go into a URL."""
    parts = line.split(":")
    if len(parts) != 3 or not rules.has(r"^[a-z0-9_.-]+$", parts[1]) or parts[1] in (".", ".."):
        return None
    if parts[0] not in PLATFORMS:
        return None
    return Board(parts[0], parts[1].lower(), parts[2], line)


def endpoint(board: Board) -> str:
    match board.platform:
        case "ashby":
            return (
                f"https://api.ashbyhq.com/posting-api/job-board/{board.slug}"
                "?includeCompensation=true"
            )
        case "greenhouse":
            return f"https://boards-api.greenhouse.io/v1/boards/{board.slug}/jobs"
        case _:
            return f"https://api.lever.co/v0/postings/{board.slug}?mode=json"


def _first(row: dict[str, Any], *names: str) -> Any:  # noqa: ANN401
    """Like Swift's `row[a] ?? row[b]`: the first key that is present, even if its value is null."""
    for name in names:
        if name in row:
            return row[name]
    return None


def _text(value: Any) -> str | None:  # noqa: ANN401
    return value if isinstance(value, str) else None


def _is_int(value: Any) -> bool:  # noqa: ANN401
    return isinstance(value, int) and not isinstance(value, bool)


def _location(row: dict[str, Any]) -> str:
    where = row.get("location")
    if isinstance(where, str):
        return where
    if isinstance(where, dict) and isinstance(where.get("name"), str):
        return str(where["name"])
    categories = row.get("categories")
    if isinstance(categories, dict) and isinstance(categories.get("location"), str):
        return str(categories["location"])
    return ""


def _opened(row: dict[str, Any]) -> datetime | None:
    # ISO8601DateFormatter without fractional seconds: a value with a fraction is not accepted.
    value = row.get("first_published")
    if isinstance(value, str) and "." not in value:
        return dates.instant(value)
    return None


def candidate(row: dict[str, Any], board: Board, now: datetime) -> Posting | None:
    """A feed row as a posting, or None if it is not an eligible internship."""
    title = _text(_first(row, "title", "text"))
    if title is None or rules.category(title) is None or row.get("isListed") is False:
        return None
    if row.get("id") is None:
        return None
    req = str(row["id"])
    loc = _location(row)
    if not (rules.us(loc) or row.get("country") == "US"):
        return None
    body = _text(row.get("descriptionPlain"))
    if body is None:
        content = _text(row.get("content"))
        body = rules.plain(content) if content is not None else ""
    if board.platform == "lever":
        lists = row.get("lists")
        for item in lists if isinstance(lists, list) else []:
            content = _text(item.get("content")) if isinstance(item, dict) else None
            body += "\n" + (rules.plain(content) if content is not None else "")
        body += "\n" + (_text(row.get("additionalPlain")) or "")
    compensation = row.get("compensation")
    summary = (
        _text(compensation.get("compensationTierSummary"))
        if isinstance(compensation, dict)
        else None
    ) or ""
    session = rules.term(title + "\n" + body, now)
    pay = rules.salary(summary + "\n" + body)
    posting = _text(_first(row, "jobUrl", "hostedUrl", "absolute_url"))
    if session is None or not rules.undergraduate(body) or pay is None or posting is None:
        return None
    if board.platform == "greenhouse":
        link: str | None = f"https://job-boards.greenhouse.io/{board.slug}/jobs/{req}#app"
    else:
        link = _text(row.get("applyUrl"))
    if link is None or web(link) is None:
        return None
    work = _text(row.get("workplaceType")) or f"{loc} {title}"
    if rules.has("hybrid", work):
        mode = "Hybrid"
    elif rules.has("remote", work):
        mode = "Remote"
    elif rules.has("on.?site|in.?office", work):
        mode = "Onsite"
    else:
        mode = "Unspecified"
    internal = row.get("internal_job_id")
    return Posting(
        company=board.company,
        title=title.strip(),
        link=link,
        posting=posting,
        req=req,
        source=board.line,
        location=loc,
        mode=mode,
        session=session,
        pay=pay,
        details=body,
        seen=now,
        opened=_opened(row),
        employer_id=f"greenhouse-{internal}" if _is_int(internal) else None,
    )


async def verify(http: Http, job: Posting) -> Literal["live", "closed", "unknown"]:
    """Is the apply page still up? Redirects to another posting or a closed page say closed.

    "unknown" means the check could not be made (no answer, throttled, server error). That is not
    the same as closed, and the caller must not treat the posting as gone.
    """
    url = web(job.link)
    if url is None:
        return "closed"
    page = await http.page(url)
    if page is None or page.status in RETRY_STATUS:
        return "unknown"
    if (
        page.status != 200
        or not page.url.startswith("https://")
        or job.req not in page.url
        or len(page.body) <= 500
    ):
        return "closed"
    closed = rules.has(_CLOSED, page.body.decode("utf-8", errors="replace"))
    return "closed" if closed else "live"


def _last_path_component(url: str) -> str:
    return unquote(urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])


async def _fill_opened(http: Http, job: Posting, now: datetime) -> None:
    """Ashby and Lever feeds have no posting date, but the posting page names one."""
    url = web(job.posting)
    if url is None or urlsplit(url).hostname not in ("jobs.ashbyhq.com", "jobs.lever.co"):
        return
    if _last_path_component(url) != job.req:
        return
    try:
        html = await http.fetch(url)
    except FeedError:
        return
    job.opened = dates.posting_date(html.decode("utf-8", errors="replace"), job.title, now)


async def fetch_board(
    http: Http, line: str, now: datetime, dated: frozenset[str] = frozenset()
) -> BoardResult:
    """One board. Never raises: a failure is reported in the result so other boards carry on."""
    board = parse_board(line)
    if board is None:
        return BoardResult(line, failed=line)
    result = BoardResult(line)
    base = endpoint(board)
    try:
        data = json.loads(await http.fetch(base))
        rows = (
            data if isinstance(data, list) else data.get("jobs") if isinstance(data, dict) else None
        )
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise FeedError(f"{base}: not a job list")
    except (FeedError, ValueError):
        result.failed = board.company
        return result
    result.checked = len(rows)
    for row in rows:
        title = _text(_first(row, "title", "text"))
        if title is None or rules.category(title) is None:
            continue
        detail = row
        if board.platform == "greenhouse":
            where = row.get("location")
            name = where.get("name") if isinstance(where, dict) else None
            if not _is_int(row.get("id")) or not isinstance(name, str) or not rules.us(name):
                continue
            try:
                full = json.loads(await http.fetch(f"{base}/{row['id']}?pay_transparency=true"))
            except FeedError as error:
                result.incomplete += error.transient  # a 404 means gone, no answer means unknown
                continue
            except ValueError:
                continue
            if not isinstance(full, dict):
                continue
            detail = {**row, **full}
        job = candidate(detail, board, now)
        if job is None:
            continue
        state = await verify(http, job)
        if state == "unknown":
            result.incomplete += 1
            continue
        if state == "closed":
            continue
        if job.opened is None and job.posting not in dated:
            await _fill_opened(http, job, now)
        job.checked = now
        result.jobs.append(job)
    result.ok = True
    return result
