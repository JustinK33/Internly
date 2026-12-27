"""How the Internly app runs the service, see `internly_common.launch`.

APPLY_DB names the database. APPLY_DRY_RUN=1 fills forms but lets nothing be sent.
"""

import os
import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI
from internly_common import launch

from apply import __version__
from apply.app import create_app
from apply.browser import Chrome
from apply.store import StoreError


def _db() -> Path:
    named = os.environ.get("APPLY_DB")
    default = Path.home() / "Library" / "Application Support" / "Internly" / "apply.db"
    return Path(named).expanduser() if named else default


def _setup() -> tuple[Path, Callable[[str], FastAPI]]:
    db = _db()
    browser = Chrome(db.parent / "apply-browser", dry_run=os.environ.get("APPLY_DRY_RUN") == "1")
    return db, lambda token: create_app(db, browser, token)


def main() -> int:
    return launch.run("apply", __version__, _setup, (StoreError, sqlite3.Error))


if __name__ == "__main__":
    sys.exit(main())
