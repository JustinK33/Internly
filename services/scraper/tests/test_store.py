import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from scraper.ats import BoardResult
from scraper.models import Posting, Source
from scraper.store import Store, StoreError

T0 = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
A, B = "ashby:a:A", "ashby:b:B"


def posting(name: str, board: str = A, now: datetime = T0, **changes: Any) -> Posting:  # noqa: ANN401
    url = f"https://jobs.example.com/{name}"
    base = {
        "company": "Co",
        "title": f"Intern {name}",
        "link": url,
        "posting": url,
        "req": name,
        "source": board,
        "seen": now,
        "checked": now,
    }
    return Posting.model_validate({**base, **changes})


def ok(line: str, *jobs: Posting) -> BoardResult:
    return BoardResult(line, jobs=list(jobs), checked=len(jobs), ok=True)


def failed(line: str) -> BoardResult:
    return BoardResult(line, failed="Co")


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "scraper.db")


def boards(store: Store) -> list[Source]:
    """The editable list, without the Simplify source that is always there."""
    return [s for s in store.sources() if not s.built_in]


def titles(store: Store, removed: bool = False) -> list[str]:
    return sorted(i.job.req for i in store.jobs(include_removed=removed))


def test_new_unchanged_and_removed_across_two_runs(store: Store) -> None:
    first = store.apply([ok(A, posting("a"), posting("b"), posting("c"))], T0)
    assert (first.new, first.removed, first.first_scan) == (3, 0, True)

    later = T0 + timedelta(minutes=15)
    second = store.apply(
        [ok(A, posting("a", now=later), posting("b", now=later), posting("d"))], later
    )
    assert (second.new, second.removed, second.first_scan) == (1, 1, False)
    assert titles(store) == ["a", "b", "d"]
    assert titles(store, removed=True) == ["a", "b", "c", "d"]
    gone = next(i for i in store.jobs(include_removed=True) if i.job.req == "c")
    assert gone.removed_at == later


def test_a_failed_board_never_removes_anything(store: Store) -> None:
    store.apply([ok(A, posting("a"), posting("b"))], T0)
    store.apply([failed(A)], T0 + timedelta(minutes=15))
    assert titles(store) == ["a", "b"]


def test_a_board_outside_the_run_is_left_alone(store: Store) -> None:
    store.apply([ok(A, posting("a")), ok(B, posting("x", B))], T0)
    store.apply([ok(A, posting("a"))], T0 + timedelta(minutes=15))
    assert titles(store) == ["a", "x"]


def test_a_returning_job_is_revived_with_its_first_seen(store: Store) -> None:
    store.apply([ok(A, posting("a"))], T0)
    store.apply([ok(A)], T0 + timedelta(minutes=15))
    assert titles(store) == []
    back = T0 + timedelta(hours=2)
    result = store.apply([ok(A, posting("a", now=back))], back)
    assert result.new == 0  # revived, not new
    [item] = store.jobs()
    assert item.removed_at is None
    assert item.job.seen == T0 and item.job.checked == back


def test_seen_is_the_first_sighting_and_opened_keeps_the_first_value(store: Store) -> None:
    opened = T0 - timedelta(days=3)
    store.apply([ok(A, posting("a", opened=opened))], T0)
    later = T0 + timedelta(days=1)
    store.apply([ok(A, posting("a", now=later, opened=None, title="Intern a v2"))], later)
    [item] = store.jobs()
    assert item.job.seen == T0 and item.job.opened == opened
    assert item.job.title == "Intern a v2"  # other fields follow the latest feed
    assert item.job.checked == later


def test_the_same_job_under_a_tracking_url_is_one_job(store: Store) -> None:
    store.apply([ok(A, posting("a"))], T0)
    tracked = posting("a", link="https://jobs.example.com/a?utm_source=x")
    assert store.apply([ok(A, tracked)], T0 + timedelta(minutes=1)).new == 0
    assert len(store.jobs()) == 1


def test_dated_lists_postings_that_already_have_an_opened_date(store: Store) -> None:
    store.apply([ok(A, posting("a", opened=T0), posting("b"))], T0)
    assert store.dated() == frozenset({"https://jobs.example.com/a"})


def test_first_scan_is_only_true_before_any_job_was_stored(store: Store) -> None:
    assert store.apply([ok(A)], T0).first_scan is True  # an empty first scan is still the first
    store.apply([ok(A, posting("a"))], T0)
    assert store.apply([ok(A, posting("a"))], T0).first_scan is False


def test_a_crash_while_applying_changes_nothing(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.apply([ok(A, posting("a"), posting("b"))], T0)
    real = store._upsert  # noqa: SLF001
    calls = 0

    def explode(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        nonlocal calls
        calls += 1
        if calls == 3:
            raise RuntimeError("disk full")
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "_upsert", explode)
    later = T0 + timedelta(minutes=15)
    with pytest.raises(RuntimeError):
        store.apply([ok(A, posting("a"), posting("n1"), posting("n2"))], later)
    monkeypatch.undo()
    assert titles(store, removed=True) == ["a", "b"]  # nothing new, b not removed


def test_data_survives_reopening(tmp_path: Path) -> None:
    path = tmp_path / "scraper.db"
    Store(path).apply([ok(A, posting("a"))], T0)
    assert titles(Store(path)) == ["a"]


def test_a_database_from_a_newer_version_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "scraper.db"
    Store(path)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(StoreError):
        Store(path)


def test_boards_are_seeded_once_and_then_owned_by_the_store(store: Store) -> None:
    assert store.boards() == []
    store.seed_boards(["ashby:a:A", "ashby:b:B"])
    store.seed_boards(["ashby:other:Other"])  # ignored: already has a list
    assert store.boards() == ["ashby:a:A", "ashby:b:B"]


def test_replacing_the_boards_removes_the_jobs_of_dropped_boards(store: Store) -> None:
    store.seed_boards([A, B])
    store.apply([ok(A, posting("a")), ok(B, posting("x", B))], T0)
    later = T0 + timedelta(minutes=5)
    assert store.set_boards([A], later) == 1
    assert store.boards() == [A]
    assert titles(store) == ["a"]
    [dropped] = [i for i in store.jobs(include_removed=True) if i.job.req == "x"]
    assert dropped.removed_at == later


def test_sources_report_health_and_job_counts(store: Store) -> None:
    store.seed_boards([A, B])
    store.apply([ok(A, posting("a"), posting("b")), failed(B)], T0)
    by_line = {s.line: s for s in boards(store)}
    assert (by_line[A].jobs, by_line[A].last_ok, by_line[A].last_error) == (2, T0, None)
    assert by_line[B].jobs == 0 and by_line[B].last_ok is None and by_line[B].last_error is not None


def test_since_returns_only_what_changed(store: Store) -> None:
    store.apply([ok(A, posting("a"), posting("b"))], T0)
    later = T0 + timedelta(hours=1)
    store.apply([ok(A, posting("a", now=later), posting("c", now=later))], later)  # b is removed
    changed = {i.job.req for i in store.jobs(since=T0 + timedelta(minutes=1), include_removed=True)}
    assert changed == {"a", "b", "c"}  # a was seen again, b was removed, c is new
    quiet = later + timedelta(minutes=5)
    assert store.jobs(since=quiet, include_removed=True) == []


def test_runs_are_kept_and_trimmed(store: Store) -> None:
    from scraper.models import RunStatus

    for i in range(60):
        store.save_run(RunStatus(id=f"r{i}", status="done", started_at=T0 + timedelta(minutes=i)))
    assert store.get_run("r59") is not None and store.get_run("r0") is None
    last = store.last_success()
    assert last is None  # finished_at was never set
    start = T0 + timedelta(hours=2)  # newer than the 60 above, or trimming would drop it
    done = RunStatus(
        id="z", status="done", started_at=start, finished_at=start + timedelta(seconds=30)
    )
    store.save_run(done)
    assert store.last_success() == start + timedelta(seconds=30)


# Incomplete boards: some postings could not be checked, so nothing may be called removed


def incomplete(line: str, count: int, *jobs: Posting) -> BoardResult:
    return BoardResult(line, jobs=list(jobs), checked=len(jobs) + count, incomplete=count, ok=True)


def test_an_incomplete_board_stores_what_it_confirmed_but_removes_nothing(store: Store) -> None:
    store.apply([ok(A, posting("a"), posting("b"))], T0)
    later = T0 + timedelta(minutes=15)
    store.apply([incomplete(A, 1, posting("a", now=later), posting("n", now=later))], later)
    assert titles(store) == ["a", "b", "n"]  # b could not be checked, so it stays; n is new


def test_an_incomplete_board_is_not_read_ok_and_says_why(store: Store) -> None:
    store.seed_boards([A])
    store.apply([ok(A, posting("a"))], T0)
    later = T0 + timedelta(minutes=15)
    store.apply([incomplete(A, 2, posting("a", now=later))], later)
    [source] = boards(store)
    assert source.last_ok == T0  # not advanced: the app must not clear `checked` from this read
    assert source.last_error == "2 postings could not be checked"
    assert source.last_error_at == later and source.incomplete == 2 and source.failures == 1


def test_one_posting_is_worded_in_the_singular(store: Store) -> None:
    store.seed_boards([A])
    store.apply([incomplete(A, 1)], T0)
    assert boards(store)[0].last_error == "1 posting could not be checked"


def test_the_next_complete_read_removes_what_is_really_gone(store: Store) -> None:
    store.apply([ok(A, posting("a"), posting("b"))], T0)
    store.apply([incomplete(A, 1, posting("a"))], T0 + timedelta(minutes=15))
    store.apply([ok(A, posting("a"))], T0 + timedelta(minutes=30))
    assert titles(store) == ["a"]


# The circuit breaker


def fails(store: Store, times: int, start: datetime = T0, line: str = A) -> datetime:
    now = start
    for _ in range(times):
        store.apply([failed(line)], now)
        now += timedelta(minutes=1)
    return now - timedelta(minutes=1)  # when the last failure happened


def test_a_board_that_keeps_failing_is_skipped_for_a_while(store: Store) -> None:
    store.seed_boards([A, B])
    last = fails(store, 2)
    assert store.open_boards(last) == {}  # two failures are not enough
    last = fails(store, 1, start=last + timedelta(minutes=1))
    assert store.open_boards(last) == {A: last + timedelta(minutes=15)}
    assert store.open_boards(last + timedelta(minutes=15)) == {}  # the cool-down is over
    [first, second] = boards(store)
    assert (first.failures, first.skipped_until) == (3, last + timedelta(minutes=15))
    assert (second.failures, second.skipped_until) == (0, None)


def test_the_cool_down_doubles_and_stops_at_six_hours(store: Store) -> None:
    now = T0
    waits = []
    for _ in range(12):
        store.apply([failed(A)], now)
        open_until = store.open_boards(now).get(A)
        waits.append(None if open_until is None else (open_until - now).total_seconds() / 60)
        now += timedelta(hours=7)  # long enough that each try follows a finished cool-down
    assert waits == [None, None, 15, 30, 60, 120, 240, 360, 360, 360, 360, 360]


def test_one_good_read_closes_the_breaker(store: Store) -> None:
    last = fails(store, 4)
    assert A in store.open_boards(last)
    store.apply([ok(A, posting("a"))], last + timedelta(hours=1))
    assert store.open_boards(last + timedelta(hours=1)) == {}
    store.seed_boards([A])
    assert boards(store)[0].failures == 0


def test_incomplete_reads_count_towards_the_breaker(store: Store) -> None:
    now = T0
    for _ in range(3):
        store.apply([incomplete(A, 1)], now)
        now += timedelta(minutes=1)
    assert A in store.open_boards(now)


def test_a_skipped_board_is_left_exactly_as_it_was(store: Store) -> None:
    store.seed_boards([A])
    last = fails(store, 3)
    before = boards(store)
    store.apply([BoardResult(A, skipped=True)], last + timedelta(minutes=5))
    assert boards(store) == before


# Opening a database written by the first version


def test_a_version_1_database_is_upgraded_and_keeps_its_data(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript(
        """
        CREATE TABLE boards (line TEXT PRIMARY KEY, position INTEGER NOT NULL);
        CREATE TABLE jobs (key TEXT PRIMARY KEY, board TEXT NOT NULL, data TEXT NOT NULL,
            first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, removed_at TEXT);
        CREATE TABLE board_state (line TEXT PRIMARY KEY, last_ok TEXT, last_error TEXT,
            last_error_at TEXT);
        CREATE TABLE runs (id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
            status TEXT NOT NULL, data TEXT NOT NULL);
        INSERT INTO boards VALUES ('ashby:a:A', 0);
        INSERT INTO board_state VALUES ('ashby:a:A', '2026-12-15T12:00:00.000000Z', NULL, NULL);
        PRAGMA user_version = 1;
        """
    )
    job = posting("a").model_dump_json(by_alias=True)
    db.execute(
        "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, NULL)",
        (
            "https://jobs.example.com/a",
            A,
            job,
            "2026-12-15T12:00:00.000000Z",
            "2026-12-15T12:00:00.000000Z",
        ),
    )
    db.close()

    store = Store(path)
    assert titles(store) == ["a"]
    [source] = boards(store)
    assert (source.line, source.last_ok, source.failures, source.skipped_until) == (A, T0, 0, None)
    assert store.apply([failed(A)], T0 + timedelta(minutes=1)).removed == 0  # new columns work
    with sqlite3.connect(path) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 2
    Store(path)  # opening it again changes nothing and does not fail
