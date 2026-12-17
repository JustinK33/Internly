import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from scraper.ats import BoardResult
from scraper.models import Posting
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
    opened = T0 - timedelta(days=30)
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
    by_line = {s.line: s for s in store.sources()}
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
