"""The queue, kept in SQLite. What a run needs is deleted as soon as the form is filled."""

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apply.models import FINISHED, Application, ApplyRequest

SCHEMA_VERSION = 1


class StoreError(Exception):
    pass


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        path.chmod(0o600)
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            self._db.close()
            raise StoreError("the database is from a newer version")
        self._db.execute("PRAGMA secure_delete = ON")  # personal data must not linger on disk
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, status TEXT NOT NULL, "
            "created TEXT NOT NULL, updated TEXT NOT NULL, request TEXT, state TEXT NOT NULL)"
        )
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS auto_submissions (at TEXT NOT NULL, day TEXT NOT NULL)"
        )
        self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def add(self, request: ApplyRequest, site: str) -> Application:
        app = Application(
            id=uuid.uuid4().hex,
            status="queued",
            site=site,
            company=request.job.company,
            title=request.job.title,
        )
        data = request.model_dump(mode="json", round_trip=True)
        with self._lock:
            self._db.execute(
                "INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?)",
                (app.id, app.status, _now(), _now(), json.dumps(data), app.model_dump_json()),
            )
        return app

    def claim(self) -> tuple[Application, ApplyRequest] | None:
        """Takes the oldest queued run. One statement, so two workers never get the same one."""
        with self._lock:
            row = self._db.execute(
                "UPDATE runs SET status = 'filling', updated = ? WHERE id = "
                "(SELECT id FROM runs WHERE status = 'queued' ORDER BY created, rowid LIMIT 1) "
                "RETURNING request, state",
                (_now(),),
            ).fetchone()
        if row is None:
            return None
        app = Application.model_validate_json(row[1]).model_copy(update={"status": "filling"})
        return app, ApplyRequest.model_validate_json(row[0])

    def save(self, app: Application) -> None:
        """A run that is over keeps no personal data, except what a submitted one sent, which the
        app reads and then deletes."""
        if app.status in ("failed", "cancelled"):
            app = app.model_copy(update={"fields": [], "learned": []})
        if app.status in FINISHED:
            app = app.model_copy(update={"canFill": False})
        # The request is only needed until the form is filled.
        keep = app.status in ("queued", "filling")
        with self._lock:
            self._db.execute(
                "UPDATE runs SET status = ?, updated = ?, state = ?, "
                "request = CASE WHEN ? THEN request ELSE NULL END WHERE id = ?",
                (app.status, _now(), app.model_dump_json(), keep, app.id),
            )

    def get(self, run_id: str) -> Application | None:
        with self._lock:
            row = self._db.execute("SELECT state FROM runs WHERE id = ?", (run_id,)).fetchone()
        return Application.model_validate_json(row[0]) if row else None

    def delete(self, run_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM runs WHERE id = ?", (run_id,))

    def recover(self) -> None:
        """After a restart the browser tabs are gone. Queued runs stay, the rest have failed."""
        with self._lock:
            rows = self._db.execute(
                "SELECT state FROM runs WHERE status NOT IN ('queued', ?, ?, ?)", FINISHED
            ).fetchall()
            old = (datetime.now(UTC) - timedelta(days=1)).isoformat()
            self._db.execute(
                "DELETE FROM runs WHERE status IN (?, ?, ?) AND updated < ?", (*FINISHED, old)
            )
        for (state,) in rows:
            app = Application.model_validate_json(state)
            self.save(
                app.model_copy(
                    update={"status": "failed", "message": "The service restarted. Run it again."}
                )
            )

    def count_auto(self, day: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO auto_submissions VALUES (?, ?)", (_now(), day))

    def auto_today(self, day: str) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM auto_submissions WHERE day = ?", (day,)
            ).fetchone()
        return int(row[0])

    def close(self) -> None:
        self._db.close()
