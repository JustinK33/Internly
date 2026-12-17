import asyncio
from datetime import UTC, datetime

import pytest
from fakeweb import FakeWeb

from scraper import ats, runner
from scraper.ats import BoardResult, endpoint, parse_board
from scraper.boards import default_boards
from scraper.runner import Scan

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def feed(web: FakeWeb, line: str, rows: list[object]) -> None:
    board = parse_board(line)
    assert board is not None
    web.json(endpoint(board), {"jobs": rows})


def run(web: FakeWeb, lines: list[str], **options: object) -> Scan:
    return asyncio.run(runner.run(web.http(), lines, NOW, **options))  # type: ignore[arg-type]


def test_blank_and_repeated_lines_are_scanned_once() -> None:
    web = FakeWeb()
    feed(web, "ashby:a:A", [])
    feed(web, "ashby:b:B", [])
    scan = run(web, ["ashby:a:A", " ashby:a:A ", "", "   ", "ashby:b:B"])
    assert sorted(web.requests) == [
        "https://api.ashbyhq.com/posting-api/job-board/a?includeCompensation=true",
        "https://api.ashbyhq.com/posting-api/job-board/b?includeCompensation=true",
    ]
    assert scan.success == {"ashby:a:A", "ashby:b:B"} and scan.failed == []


def test_a_failed_board_does_not_stop_the_others() -> None:
    web = FakeWeb()
    feed(web, "ashby:good:Good", [{"id": "1"}, {"id": "2"}])
    scan = run(web, ["ashby:bad:Bad", "ashby:good:Good", "nonsense"])
    assert scan.success == {"ashby:good:Good"}
    assert sorted(scan.failed) == ["Bad", "nonsense"]
    assert scan.checked == 2


def test_an_unexpected_error_in_one_board_is_contained(monkeypatch: pytest.MonkeyPatch) -> None:
    real = ats.fetch_board

    async def flaky(
        http: object, line: str, now: datetime, dated: frozenset[str] = frozenset()
    ) -> BoardResult:
        if "boom" in line:
            raise RuntimeError("parser bug")
        return await real(http, line, now, dated)  # type: ignore[arg-type]

    monkeypatch.setattr("scraper.runner.fetch_board", flaky)
    web = FakeWeb()
    feed(web, "ashby:ok:Ok", [])
    scan = run(web, ["ashby:boom:Boom", "ashby:ok:Ok"])
    assert scan.success == {"ashby:ok:Ok"} and scan.failed == ["Boom"]


def test_at_most_n_boards_run_at_once() -> None:
    web = FakeWeb(delay=0.01)
    lines = [f"ashby:b{i}:B{i}" for i in range(20)]
    for line in lines:
        feed(web, line, [])
    assert run(web, lines, concurrency=3).success == set(lines)
    assert web.max_inflight == 3


def test_progress_reports_every_board() -> None:
    web = FakeWeb()
    lines = ["ashby:a:A", "ashby:b:B", "ashby:c:C"]
    for line in lines:
        feed(web, line, [])
    seen: list[tuple[int, int]] = []

    async def progress(done: int, total: int) -> None:
        seen.append((done, total))

    run(web, lines, progress=progress)
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_default_boards_are_valid_and_unique() -> None:
    boards = default_boards()
    assert len(boards) > 100 and len(set(boards)) == len(boards)
    assert all(parse_board(line) is not None for line in boards)


def test_scan_keeps_the_result_of_every_board() -> None:
    web = FakeWeb()
    feed(web, "ashby:good:Good", [])
    scan = run(web, ["ashby:good:Good", "ashby:bad:Bad", "nonsense"])
    by_line = {r.line: r for r in scan.boards}
    assert set(by_line) == {"ashby:good:Good", "ashby:bad:Bad", "nonsense"}
    assert by_line["ashby:good:Good"].ok
    assert not by_line["ashby:bad:Bad"].ok and not by_line["nonsense"].ok


def test_boards_that_are_cooling_down_are_not_fetched() -> None:
    web = FakeWeb()
    feed(web, "ashby:a:A", [])
    feed(web, "ashby:b:B", [])
    scan = run(web, ["ashby:a:A", "ashby:b:B"], skip={"ashby:b:B"})
    assert scan.success == {"ashby:a:A"} and scan.failed == []
    assert scan.skipped == ["B"]
    assert all("/b?" not in url for url in web.requests)
    skipped = [r for r in scan.boards if r.skipped]
    assert [r.line for r in skipped] == ["ashby:b:B"]


def test_boards_with_postings_that_could_not_be_checked_are_listed() -> None:
    from test_ats import ashby_row

    web = FakeWeb()
    feed(web, "ashby:a:A", [ashby_row()])
    web.page("https://jobs.ashbyhq.com/acme/abc-123/application", status=503)
    scan = run(web, ["ashby:a:A"])
    assert scan.incomplete == ["A"] and scan.jobs == []
    assert scan.success == {"ashby:a:A"}  # the feed itself was read
