"""Run a scan every `interval` seconds, counted from the end of the last attempt."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

log = logging.getLogger(__name__)


async def loop(
    scan: Callable[[], Awaitable[None]],
    last_success: Callable[[], datetime | None],
    interval: float,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    """Scan at once if the last good scan is older than `interval`, then keep scanning.

    A scan that raises is logged and counts as an attempt, so a broken scan is retried after the
    interval and not in a tight loop. Runs until cancelled.
    """
    last_attempt: datetime | None = None
    while True:
        marks = [m for m in (last_success(), last_attempt) if m is not None]
        wait = interval - (clock() - max(marks)).total_seconds() if marks else 0
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            await scan()
        except Exception:
            log.exception("scheduled scan failed")
        last_attempt = clock()
