"""How the Internly app runs the service: `python -B -I -X utf8 -m scraper.serve`.

See `internly_common.launch` for the handshake and the exit codes.
"""

import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI
from internly_common import launch

from scraper import __version__
from scraper.app import create_app
from scraper.config import from_env
from scraper.store import StoreError


def _setup() -> tuple[Path, Callable[[str], FastAPI]]:
    config = from_env()
    return config.db, lambda token: create_app(config=config, token=token)


def main() -> int:
    return launch.run("scraper", __version__, _setup, (StoreError, sqlite3.Error))


if __name__ == "__main__":
    sys.exit(main())
