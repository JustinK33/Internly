"""The launcher the app uses, run as a real process: token, port, lock, and exit on stdin close."""

import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

TOKEN = "t" * 43
SRC = Path(__file__).parents[1] / "src" / "scraper"


def launch_command() -> list[str]:
    """`-I` ignores PYTHONPATH, so when a test run points it at another copy of the package (as the
    mutation check does), the subprocess has to be told the same way."""
    path = os.environ.get("PYTHONPATH", "").split(os.pathsep)[0]
    if not path:
        return ["-m", "scraper.serve"]
    boot = f"import sys; sys.path.insert(0, {path!r}); from scraper.serve import main"
    return ["-c", boot + "; raise SystemExit(main())"]


class Service:
    def __init__(self, db: Path, token: str | None = TOKEN, code: list[str] | None = None) -> None:
        self.db = db
        self.token = token
        command = code or launch_command()
        env = {"SCRAPER_DB": str(db), "SCRAPER_INTERVAL": "0", "SCRAPER_SIMPLIFY_INTERVAL": "0"}
        self.process = subprocess.Popen(
            [sys.executable, "-B", "-I", "-X", "utf8", *command],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
        )
        assert self.process.stdin is not None
        if token is not None:
            self.process.stdin.write(token + "\n")
            self.process.stdin.flush()
        self.port: int | None = None

    def ready(self, timeout: float = 15) -> dict[str, Any]:
        """The ready line the app waits for. Kills the process if it never comes."""
        assert self.process.stdout is not None
        timer = threading.Timer(timeout, self.process.kill)
        timer.start()
        try:
            line = self.process.stdout.readline()
        finally:
            timer.cancel()
        event: dict[str, Any] = json.loads(line)
        self.port = event["port"]
        return event

    def get(self, path: str, token: str | None = TOKEN, method: str = "GET") -> tuple[int, Any]:
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method)
        if token is not None:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"null")

    def close_stdin(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        for stream in (self.process.stdout, self.process.stderr):
            if stream:
                stream.close()


@pytest.fixture
def services(tmp_path: Path) -> Iterator[list[Service]]:
    started: list[Service] = []
    yield started
    for service in started:
        service.stop()


def start(services: list[Service], tmp_path: Path, **kwargs: Any) -> Service:  # noqa: ANN401
    service = Service(tmp_path / "scraper.db", **kwargs)
    services.append(service)
    return service


def test_it_prints_a_ready_line_with_a_port_that_answers(
    services: list[Service], tmp_path: Path
) -> None:
    service = start(services, tmp_path)
    event = service.ready()
    assert event["event"] == "ready" and isinstance(event["port"], int) and event["port"] > 0
    assert event["version"]
    assert service.get("/v1/health") == (200, {"status": "ok", "version": event["version"]})


def test_it_listens_on_this_mac_only_and_picks_its_own_port(
    services: list[Service], tmp_path: Path
) -> None:
    first = start(services, tmp_path / "a")
    second = start(services, tmp_path / "b")
    port = first.ready()["port"]
    assert port != second.ready()["port"]
    if shutil.which("lsof") is None:
        pytest.skip("lsof is not available")
    listening = subprocess.run(
        ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-a", "-p", str(first.process.pid)],
        capture_output=True,
        text=True,
    ).stdout
    assert f"127.0.0.1:{port}" in listening, listening
    assert f"*:{port}" not in listening, listening  # not on every network interface


@pytest.mark.parametrize("path", ["/v1/health", "/v1/jobs", "/v1/sources", "/v1/stats"])
def test_every_route_needs_the_token(services: list[Service], tmp_path: Path, path: str) -> None:
    service = start(services, tmp_path)
    service.ready()
    assert service.get(path, token=None)[0] == 401
    assert service.get(path, token="wrong")[0] == 401
    assert service.get(path, token=TOKEN + "x")[0] == 401
    assert service.get(path, token=TOKEN[:-1])[0] == 401
    assert service.get(path)[0] == 200


def test_writes_and_runs_need_the_token_too(services: list[Service], tmp_path: Path) -> None:
    service = start(services, tmp_path)
    service.ready()
    assert service.get("/v1/runs", token=None, method="POST")[0] == 401
    assert service.get("/v1/sources", token="nope", method="PUT")[0] == 401
    assert service.get("/v1/jobs", token=None, method="OPTIONS")[0] == 401  # no CORS preflight


def test_the_token_is_never_written_to_the_output(services: list[Service], tmp_path: Path) -> None:
    service = start(services, tmp_path)
    service.ready()
    service.get("/v1/jobs")
    service.get("/v1/jobs", token="wrong")
    service.close_stdin()
    service.process.wait(timeout=10)
    assert service.process.stderr is not None
    assert TOKEN not in service.process.stderr.read()


def test_it_exits_by_itself_when_the_app_goes_away(services: list[Service], tmp_path: Path) -> None:
    service = start(services, tmp_path)
    service.ready()
    service.close_stdin()  # what happens when the app quits or is killed
    assert service.process.wait(timeout=3) == 0


def test_it_exits_cleanly_on_sigterm(services: list[Service], tmp_path: Path) -> None:
    service = start(services, tmp_path)
    service.ready()
    service.process.send_signal(signal.SIGTERM)
    assert service.process.wait(timeout=5) == 0


def test_a_second_service_on_the_same_database_exits_with_2(
    services: list[Service], tmp_path: Path
) -> None:
    first = start(services, tmp_path)
    first.ready()
    second = start(services, tmp_path)
    assert second.process.wait(timeout=15) == 2
    assert second.process.stderr is not None
    assert "another scraper service" in second.process.stderr.read()
    assert first.get("/v1/health")[0] == 200  # the first one is untouched


def test_the_lock_is_released_when_the_service_exits(
    services: list[Service], tmp_path: Path
) -> None:
    first = start(services, tmp_path)
    first.ready()
    first.close_stdin()
    first.process.wait(timeout=5)
    again = start(services, tmp_path)
    assert again.ready()["event"] == "ready"


@pytest.mark.parametrize("token", ["", "short", "x" * 31])
def test_a_missing_or_short_token_exits_with_4_and_is_not_echoed(
    services: list[Service], tmp_path: Path, token: str
) -> None:
    service = start(services, tmp_path, token=token)
    assert service.process.wait(timeout=15) == 4
    assert service.process.stderr is not None
    stderr = service.process.stderr.read()
    assert "token" in stderr and (token not in stderr or token == "")


def test_no_token_line_at_all_exits_with_4(services: list[Service], tmp_path: Path) -> None:
    service = start(services, tmp_path, token=None)
    service.close_stdin()
    assert service.process.wait(timeout=15) == 4


def test_a_database_from_a_newer_version_exits_with_3_and_is_left_alone(
    services: list[Service], tmp_path: Path
) -> None:
    db = tmp_path / "scraper.db"
    with sqlite3.connect(db) as raw:
        raw.execute("PRAGMA user_version = 99")
    before = db.read_bytes()
    service = start(services, tmp_path)
    assert service.process.wait(timeout=15) == 3
    assert service.process.stderr is not None
    assert "newer version" in service.process.stderr.read()
    assert db.read_bytes() == before


def test_running_never_writes_into_the_package_folder(
    services: list[Service], tmp_path: Path
) -> None:
    """The bundle is signed, so a changed file inside it would break the signature."""
    copy = tmp_path / "pkg" / "scraper"
    shutil.copytree(SRC, copy, ignore=shutil.ignore_patterns("__pycache__"))
    before = sorted(p.relative_to(copy) for p in copy.rglob("*"))
    code = [
        "-c",
        f"import sys; sys.path.insert(0, {str(copy.parent)!r}); "
        "from scraper.serve import main; raise SystemExit(main())",
    ]
    service = start(services, tmp_path, code=code)
    service.ready()
    service.get("/v1/jobs")
    service.close_stdin()
    assert service.process.wait(timeout=5) == 0
    assert sorted(p.relative_to(copy) for p in copy.rglob("*")) == before


def test_it_stays_responsive_when_nobody_reads_its_stdout(
    services: list[Service], tmp_path: Path
) -> None:
    """The app reads only the ready line. Anything else written to stdout fills the 64 KB pipe and
    freezes the service, so a flood of requests must not put a single byte there."""
    service = start(services, tmp_path)
    service.ready()
    for _ in range(1500):  # an access-log line each would be well over 64 KB
        assert service.get("/v1/health")[0] == 200
