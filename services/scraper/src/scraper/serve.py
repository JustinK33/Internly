"""How the Internly app runs the service: `python -B -I -X utf8 -m scraper.serve`.

The app writes one line to our stdin, a secret token, and keeps that pipe open for as long as it
lives. We close down when the pipe closes, so the service cannot outlive the app, however the app
ends. Once ready we print one JSON line to stdout with the port we picked.

Exit codes: 0 normal, 2 another service already uses this database, 3 the database cannot be used
(for example it is from a newer version), 4 no usable token.
"""

import fcntl
import json
import os
import signal
import socket
import sqlite3
import sys
import threading
from pathlib import Path
from typing import IO

import uvicorn

from scraper import __version__
from scraper.app import create_app
from scraper.config import from_env
from scraper.store import StoreError

MIN_TOKEN = 32  # characters
GRACE = 5.0  # seconds to finish after the app is gone, then we leave regardless

EXIT_LOCKED, EXIT_STORE, EXIT_TOKEN = 2, 3, 4


def _lock(db: Path) -> IO[str] | None:
    """Hold an exclusive lock for as long as we run. None if someone else has it."""
    db.parent.mkdir(parents=True, exist_ok=True)
    handle = open(db.with_name(db.name + ".lock"), "a")  # noqa: SIM115
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _watch_stdin(server: uvicorn.Server) -> None:
    """Wait for the app to close its end of the pipe, then shut down."""
    sys.stdin.read()
    server.should_exit = True
    threading.Timer(GRACE, lambda: os._exit(0)).start()


def main() -> int:
    token = sys.stdin.readline().strip()
    if len(token) < MIN_TOKEN:
        print(
            f"no usable token: expected at least {MIN_TOKEN} characters on stdin", file=sys.stderr
        )
        return EXIT_TOKEN
    config = from_env()
    lock = _lock(config.db)
    if lock is None:
        print("another scraper service is running on this database", file=sys.stderr)
        return EXIT_LOCKED
    try:
        app = create_app(config=config, token=token)
    except (StoreError, sqlite3.Error) as error:
        print(f"cannot use the database {config.db}: {error}", file=sys.stderr)
        return EXIT_STORE

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))  # this Mac only, any free port
    listener.listen()
    # The access log goes to stdout, which the app reads only once (the ready line). Left on, it
    # fills the 64 KB pipe and blocks the whole event loop. stdout carries the ready line only.
    server = uvicorn.Server(uvicorn.Config(app, log_level="info", access_log=False))
    threading.Thread(target=_watch_stdin, args=(server,), daemon=True).start()

    def stop(signum: int, frame: object) -> None:
        server.should_exit = True

    # Before saying we are ready: uvicorn installs its own handlers only once it runs, and a
    # signal in between must not kill us without a clean shutdown.
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    ready = {"event": "ready", "port": listener.getsockname()[1], "version": __version__}
    print(json.dumps(ready), flush=True)
    server.run(sockets=[listener])
    return 0


if __name__ == "__main__":
    sys.exit(main())
