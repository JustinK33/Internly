"""Scan a list of boards, a few at a time. Ported from `Scanner.run`."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from datetime import datetime

from scraper.ats import BoardResult, fetch_board, parse_board
from scraper.fetch import Http
from scraper.models import Posting

log = logging.getLogger(__name__)

DEFAULT_CONCURRENCY = 6  # boards at once, same as the Swift scanner

Progress = Callable[[int, int], Awaitable[None]]


@dataclass
class Scan:
    jobs: list[Posting] = field(default_factory=list)
    success: set[str] = field(default_factory=set)
    failed: list[str] = field(default_factory=list)
    checked: int = 0
    boards: list[BoardResult] = field(default_factory=list)  # one per board, in finish order
    incomplete: list[str] = field(default_factory=list)  # boards with postings left unchecked
    skipped: list[str] = field(default_factory=list)  # boards left out while they cool down


async def _board(http: Http, line: str, now: datetime, dated: frozenset[str]) -> BoardResult:
    try:
        return await fetch_board(http, line, now, dated)
    except Exception:
        # A bug in one board's parsing must not lose the other boards' results.
        log.exception("board %s crashed", line)
        board = parse_board(line)
        return BoardResult(line, failed=board.company if board else line)


async def run(
    http: Http,
    lines: list[str],
    now: datetime,
    dated: frozenset[str] = frozenset(),
    concurrency: int = DEFAULT_CONCURRENCY,
    progress: Progress | None = None,
    skip: Collection[str] = (),
) -> Scan:
    """Scan the boards. Lines in `skip` are not fetched: they are reported as skipped."""
    unique = list(dict.fromkeys(line.strip() for line in lines if line.strip()))
    gate = asyncio.Semaphore(concurrency)
    scan = Scan()
    done = 0

    async def one(line: str) -> None:
        nonlocal done
        if line in skip:
            result = BoardResult(line, skipped=True)
            board = parse_board(line)
            scan.skipped.append(board.company if board else line)
        else:
            async with gate:
                result = await _board(http, line, now, dated)
        scan.boards.append(result)
        scan.jobs += result.jobs
        scan.checked += result.checked
        if result.ok:
            scan.success.add(line)
            if result.incomplete:
                board = parse_board(line)
                scan.incomplete.append(board.company if board else line)
        elif result.failed is not None:
            scan.failed.append(result.failed)
        done += 1
        if progress:
            await progress(done, len(unique))

    await asyncio.gather(*(one(line) for line in unique))
    return scan
