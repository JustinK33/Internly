"""The real process behaviour (lock, stdin, signals) is covered by each service's own tests."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from internly_common import launch
from internly_common.auth import require_token


def test_only_the_exact_bearer_token_gets_in() -> None:
    app = FastAPI()
    require_token(app, "secret")

    @app.get("/x")
    def x() -> str:
        return "ok"

    client = TestClient(app)
    assert client.get("/x").status_code == 401
    assert client.get("/x", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/x", headers={"Authorization": "secret"}).status_code == 401
    assert client.get("/x", headers={"Authorization": "Bearer secret"}).status_code == 200


def test_a_database_can_be_locked_only_once(tmp_path: Path) -> None:
    first = launch._lock(tmp_path / "a" / "x.db")
    assert first is not None
    assert launch._lock(tmp_path / "a" / "x.db") is None
    first.close()
    again = launch._lock(tmp_path / "a" / "x.db")
    assert again is not None
    again.close()
