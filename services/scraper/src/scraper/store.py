"""SQLite storage: what the service has seen, when, and which postings have gone.

Plain `sqlite3`, one connection guarded by a lock so it can be used from worker threads. A scan is
applied in a single transaction, so a crash leaves the database as it was.

A posting is removed when its board was read successfully and the posting was not on it. A board
that failed or was not scanned never removes anything. This is what the app does today by clearing
`checked` on the jobs of boards that scanned fine.
"""

import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scraper import dates
from scraper.ats import BoardResult
from scraper.models import Item, Posting, RunStatus, Source
from scraper.simplify import LINE as SIMPLIFY
from scraper.text import canonical

SCHEMA_VERSION = 2
KEEP_RUNS = 50
BREAKER_AFTER = 3  # failed reads in a row before a board is skipped
COOL_DOWN = timedelta(minutes=15)  # the first skip, doubling for each further failure
COOL_DOWN_MAX = timedelta(hours=6)
KEEP_REMOVED = timedelta(days=14)  # how long a removed posting stays in the database

_SCHEMA = """
CREATE TABLE boards (line TEXT PRIMARY KEY, position INTEGER NOT NULL);
CREATE TABLE jobs (
    key TEXT PRIMARY KEY,
    board TEXT NOT NULL,
    data TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    removed_at TEXT
);
CREATE INDEX jobs_board ON jobs (board);
CREATE TABLE board_state (
    line TEXT PRIMARY KEY, last_ok TEXT, last_error TEXT, last_error_at TEXT,
    failures INTEGER NOT NULL DEFAULT 0, open_until TEXT, incomplete INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE runs (
    id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL,
    data TEXT NOT NULL
);
"""


class StoreError(Exception):
    pass


@dataclass
class Applied:
    new: int
    removed: int
    first_scan: bool


def _text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


class Store:
    def __init__(self, path: Path | str) -> None:
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        # Look before changing anything: even switching to WAL rewrites the file header.
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            self._db.close()
            raise StoreError(f"{path} is from a newer version ({version}), not opening it")
        self._db.execute("PRAGMA journal_mode = WAL")
        if version == 0:
            with self._tx() as db:
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        elif version == 1:
            with self._tx() as db:  # the circuit breaker columns
                db.execute("ALTER TABLE board_state ADD COLUMN failures INTEGER NOT NULL DEFAULT 0")
                db.execute("ALTER TABLE board_state ADD COLUMN open_until TEXT")
                db.execute(
                    "ALTER TABLE board_state ADD COLUMN incomplete INTEGER NOT NULL DEFAULT 0"
                )
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    # Boards

    def boards(self) -> list[str]:
        with self._lock:
            rows = self._db.execute("SELECT line FROM boards ORDER BY position").fetchall()
        return [row[0] for row in rows]

    def seed_boards(self, lines: Sequence[str]) -> None:
        """Set the list on first run. Does nothing once there is a list."""
        with self._tx() as db:
            if db.execute("SELECT 1 FROM boards LIMIT 1").fetchone() is None:
                db.executemany(
                    "INSERT INTO boards VALUES (?, ?)", [(line, i) for i, line in enumerate(lines)]
                )

    def migrate_boards(self, former: Sequence[str], current: Sequence[str], now: datetime) -> bool:
        """Move a list that is still the old default to the new one. A list someone edited stays."""
        if list(former) == list(current) or self.boards() != list(former):
            return False
        self.set_boards(current, now)
        return True

    def set_boards(self, lines: Sequence[str], now: datetime) -> int:
        """Replace the list. Jobs of boards no longer on it are removed, and counted."""
        keep = list(dict.fromkeys(lines))
        with self._tx() as db:
            db.execute("DELETE FROM boards")
            db.executemany("INSERT INTO boards VALUES (?, ?)", [(b, i) for i, b in enumerate(keep)])
            marks = ",".join("?" * len(keep))
            cursor = db.execute(
                "UPDATE jobs SET removed_at = ? WHERE removed_at IS NULL AND board != ? "
                f"AND board NOT IN ({marks})",
                [_text(now), SIMPLIFY, *keep],
            )
            return cursor.rowcount

    # Jobs

    def _upsert(
        self, db: sqlite3.Connection, key: str, board: str, job: Posting, now: datetime
    ) -> bool:
        """Store a posting. True if it was never seen before. A returning one is revived."""
        row = db.execute("SELECT data, first_seen FROM jobs WHERE key = ?", (key,)).fetchone()
        stamp = _text(now)
        old = Posting.model_validate_json(row[0]) if row else None
        merged = job.model_copy(
            update={
                "seen": old.seen if old else now,
                "opened": (old.opened if old else None) or job.opened,
            }
        )
        # Only the last week is kept, whichever source it came from. A posting with no date counts
        # from the day it was first seen. An old one is never stored, and one that grew old is
        # removed and stays removed, so it cannot come back on the next scan.
        if not dates.fresh(merged.opened or merged.seen, now):
            if row:
                db.execute(
                    "UPDATE jobs SET removed_at = COALESCE(removed_at, ?) WHERE key = ?",
                    (stamp, key),
                )
            return False
        if row is None:
            db.execute(
                "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, NULL)",
                (key, board, merged.model_dump_json(by_alias=True), stamp, stamp),
            )
            return True
        db.execute(
            "UPDATE jobs SET board = ?, data = ?, last_seen = ?, removed_at = NULL WHERE key = ?",
            (board, merged.model_dump_json(by_alias=True), stamp, key),
        )
        return False

    def apply(self, results: Sequence[BoardResult], now: datetime) -> Applied:
        stamp = _text(now)
        with self._tx() as db:
            # The first time these sources are stored. Another source may have been stored before.
            lines = [r.line for r in results]
            marks = ",".join("?" * len(lines))
            first = (
                db.execute(f"SELECT 1 FROM jobs WHERE board IN ({marks}) LIMIT 1", lines).fetchone()
                is None
            )
            new = removed = 0
            for result in results:
                if result.skipped:
                    continue  # not scanned, so nothing is known
                if not result.ok:
                    self._fail(db, result.line, now, "could not be read", 0)
                    continue
                found: set[str] = set()
                for job in result.jobs:
                    key = canonical(job.link)
                    found.add(key)
                    new += self._upsert(db, key, result.line, job, now)
                if result.incomplete:
                    # Some postings could not be checked, so a missing one may just be unchecked.
                    # Keep what was confirmed, but remove nothing and do not count it as read.
                    count = result.incomplete
                    noun = "posting" if count == 1 else "postings"
                    self._fail(db, result.line, now, f"{count} {noun} could not be checked", count)
                    continue
                rows = db.execute(
                    "SELECT key FROM jobs WHERE board = ? AND removed_at IS NULL", (result.line,)
                ).fetchall()
                gone = [row[0] for row in rows if row[0] not in found]
                db.executemany(
                    "UPDATE jobs SET removed_at = ? WHERE key = ?", [(stamp, key) for key in gone]
                )
                removed += len(gone)
                db.execute(
                    "INSERT INTO board_state (line, last_ok) VALUES (?, ?) "
                    "ON CONFLICT(line) DO UPDATE SET last_ok = excluded.last_ok, failures = 0, "
                    "open_until = NULL, incomplete = 0",
                    (result.line, stamp),
                )
        return Applied(new, removed, first)

    def _fail(
        self, db: sqlite3.Connection, line: str, now: datetime, reason: str, incomplete: int
    ) -> None:
        """Record a failed or incomplete read, and open the breaker if that keeps happening."""
        row = db.execute("SELECT failures FROM board_state WHERE line = ?", (line,)).fetchone()
        failures = (row[0] if row else 0) + 1
        open_until = None
        if failures >= BREAKER_AFTER:
            wait = min(COOL_DOWN_MAX, COOL_DOWN * 2 ** (failures - BREAKER_AFTER))
            open_until = _text(now + wait)
        db.execute(
            "INSERT INTO board_state (line, last_error, last_error_at, failures, open_until, "
            "incomplete) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(line) DO UPDATE SET "
            "last_error = excluded.last_error, last_error_at = excluded.last_error_at, "
            "failures = excluded.failures, open_until = excluded.open_until, "
            "incomplete = excluded.incomplete",
            (line, reason, _text(now), failures, open_until, incomplete),
        )

    def open_boards(self, now: datetime) -> dict[str, datetime]:
        """Boards to leave alone for now, with when they are tried again."""
        with self._lock:
            rows = self._db.execute(
                "SELECT line, open_until FROM board_state WHERE open_until > ?", (_text(now),)
            ).fetchall()
        return {line: _moment(until) for line, until in rows if until}  # type: ignore[misc]

    def jobs(self, since: datetime | None = None, include_removed: bool = False) -> list[Item]:
        sql = "SELECT data, removed_at FROM jobs WHERE 1 = 1"
        args: list[str] = []
        if not include_removed:
            sql += " AND removed_at IS NULL"
        if since is not None:
            sql += " AND (last_seen > ? OR removed_at > ?)"
            args += [_text(since), _text(since)]
        with self._lock:
            rows = self._db.execute(sql + " ORDER BY first_seen, key", args).fetchall()
        return [
            Item(job=Posting.model_validate_json(data), removed_at=_moment(removed))
            for data, removed in rows
        ]

    def dated(self) -> frozenset[str]:
        """Posting pages whose opened date is already known, so they need not be fetched again."""
        with self._lock:
            rows = self._db.execute("SELECT data FROM jobs").fetchall()
        postings = (Posting.model_validate_json(row[0]) for row in rows)
        return frozenset(p.posting for p in postings if p.opened is not None)

    def sources(self) -> list[Source]:
        return [*self._boards(), self._simplify()]

    def _simplify(self) -> Source:
        with self._lock:
            count = self._db.execute(
                "SELECT COUNT(*) FROM jobs WHERE board = ? AND removed_at IS NULL", (SIMPLIFY,)
            ).fetchone()[0]
            state = self._db.execute(
                "SELECT last_ok, last_error, last_error_at, failures FROM board_state "
                "WHERE line = ?",
                (SIMPLIFY,),
            ).fetchone()
        ok, error, error_at, failures = state or (None, None, None, 0)
        return Source(
            line=SIMPLIFY,
            jobs=count,
            last_ok=_moment(ok),
            last_error=error,
            last_error_at=_moment(error_at),
            failures=failures,
            built_in=True,
        )

    def purge(self, now: datetime) -> int:
        """Forget postings that were removed a while ago, so the database does not grow forever."""
        with self._tx() as db:
            return db.execute(
                "DELETE FROM jobs WHERE removed_at IS NOT NULL AND removed_at < ?",
                (_text(now - KEEP_REMOVED),),
            ).rowcount

    def _boards(self) -> list[Source]:
        with self._lock:
            rows = self._db.execute(
                "SELECT b.line, "
                "(SELECT COUNT(*) FROM jobs j WHERE j.board = b.line AND j.removed_at IS NULL), "
                "s.last_ok, s.last_error, s.last_error_at, "
                "COALESCE(s.failures, 0), s.open_until, COALESCE(s.incomplete, 0) "
                "FROM boards b LEFT JOIN board_state s ON s.line = b.line ORDER BY b.position"
            ).fetchall()
        return [
            Source(
                line=line,
                jobs=count,
                last_ok=_moment(ok),
                last_error=error,
                last_error_at=_moment(error_at),
                failures=failures,
                skipped_until=_moment(until),
                incomplete=incomplete,
            )
            for line, count, ok, error, error_at, failures, until, incomplete in rows
        ]

    # Runs

    def save_run(self, run: RunStatus) -> None:
        with self._tx() as db:
            db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?, ?)",
                (
                    run.id,
                    _text(run.started_at),
                    _text(run.finished_at) if run.finished_at else None,
                    run.status,
                    run.model_dump_json(by_alias=True),
                ),
            )
            db.execute(
                "DELETE FROM runs WHERE id NOT IN "
                "(SELECT id FROM runs ORDER BY started_at DESC LIMIT ?)",
                (KEEP_RUNS,),
            )

    def get_run(self, run_id: str) -> RunStatus | None:
        with self._lock:
            row = self._db.execute("SELECT data FROM runs WHERE id = ?", (run_id,)).fetchone()
        return RunStatus.model_validate_json(row[0]) if row else None

    def last_success(self) -> datetime | None:
        with self._lock:
            row = self._db.execute(
                "SELECT MAX(finished_at) FROM runs WHERE status = 'done'"
            ).fetchone()
        return _moment(row[0])
