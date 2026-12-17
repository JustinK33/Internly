import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from scraper.scheduler import loop

INTERVAL = 0.05


def now() -> datetime:
    return datetime.now(UTC)


class Scans:
    def __init__(self, fail: bool = False) -> None:
        self.count = 0
        self.fail = fail

    async def __call__(self) -> None:
        self.count += 1
        await asyncio.sleep(0)  # yield, so a loop that spins fails the test instead of hanging it
        if self.fail:
            raise RuntimeError("scan crashed")


async def run_for(seconds: float, scans: Scans, last: datetime | None) -> None:
    task = asyncio.create_task(loop(scans, lambda: last, INTERVAL, now))
    await asyncio.sleep(seconds)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def test_scans_repeat_on_the_interval() -> None:
    scans = Scans()
    asyncio.run(run_for(0.32, scans, last=None))
    assert 4 <= scans.count <= 8


def test_a_stale_start_scans_at_once() -> None:
    scans = Scans()
    asyncio.run(run_for(0.02, scans, last=now() - timedelta(hours=1)))
    assert scans.count == 1


def test_a_fresh_start_waits_for_the_rest_of_the_interval() -> None:
    scans = Scans()
    asyncio.run(run_for(0.02, scans, last=now()))
    assert scans.count == 0


def test_a_crashing_scan_neither_stops_the_loop_nor_spins() -> None:
    scans = Scans(fail=True)
    asyncio.run(run_for(0.32, scans, last=None))
    assert 3 <= scans.count <= 8  # kept going, but waited between tries


def test_cancelling_stops_it_cleanly() -> None:
    async def go() -> None:
        scans = Scans()
        task = asyncio.create_task(loop(scans, lambda: None, 60, now))
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.done()

    asyncio.run(go())
