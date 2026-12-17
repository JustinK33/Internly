import asyncio
import time
from pathlib import Path
from typing import Any

from fakeweb import FakeWeb
from fastapi.testclient import TestClient
from test_api import BOARD, FEED, config, scan, site

from scraper.app import create_app
from scraper.store import Store


class Network:
    """A stand-in for the network lookup that can be switched on and off."""

    def __init__(self, up: bool = True) -> None:
        self.up = up
        self.asked = 0

    async def __call__(self) -> bool:
        self.asked += 1
        return self.up


def test_status_when_idle(tmp_path: Path) -> None:
    app = create_app(client=site().client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        body = client.get("/v1/status").json()
        assert body["running"] is False and body["offline"] is False
        assert body["done"] == 0 and body["total"] == 0
        assert body["lastRun"] is None and body["lastSuccessAt"] is None


def test_status_follows_a_run_and_remembers_the_last_one(tmp_path: Path) -> None:
    web = site(delay=0.15)
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        run = client.post("/v1/runs").json()
        during = client.get("/v1/status").json()
        assert during["running"] is True and during["done"] <= during["total"]
        scan_done = scan(client)
        after = client.get("/v1/status").json()
        assert after["running"] is False and after["lastRun"]["id"] == run["id"]
        assert after["lastRun"]["status"] == "done" and scan_done["status"] == "done"
        assert after["lastSuccessAt"] is not None


def test_status_names_the_simplify_read(tmp_path: Path) -> None:
    app = create_app(client=site().client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        assert client.get("/v1/status").json()["simplifyLastOk"] is None


def test_no_network_means_no_scan_and_nothing_changes(tmp_path: Path) -> None:
    web = site()
    net = Network(up=False)
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path), online=net)
    with TestClient(app) as client:
        run = scan(client)
        assert run["status"] == "offline"
        assert web.requests == []  # nothing was fetched
        status = client.get("/v1/status").json()
        assert status["offline"] is True and status["lastSuccessAt"] is None
        [source] = [s for s in client.get("/v1/sources").json()["sources"] if not s["builtIn"]]
        assert source["failures"] == 0 and source["lastError"] is None  # the board was not blamed
        assert client.get("/v1/jobs").json()["jobs"] == []

        net.up = True
        again = scan(client)
        assert again["status"] == "done" and again["jobs"] == 1
        assert client.get("/v1/status").json()["offline"] is False


def test_offline_runs_never_open_the_breaker(tmp_path: Path) -> None:
    web = site()
    net = Network(up=False)
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path), online=net)
    with TestClient(app) as client:
        for _ in range(6):
            assert scan(client)["status"] == "offline"
        net.up = True
        assert scan(client)["status"] == "done"  # not skipped as a failing board


def test_the_scheduler_tries_again_soon_when_there_is_no_network(tmp_path: Path) -> None:
    waits: list[float] = []
    net = Network(up=False)

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 2:
            net.up = True  # the network came back during the second wait
        await asyncio.sleep(0)

    web = site()
    app = create_app(
        client=web.client(),
        boards=[BOARD],
        config=config(tmp_path, interval=900),
        sleep=sleep,
        online=net,
    )
    with TestClient(app):
        end = time.monotonic() + 5
        while time.monotonic() < end and FEED not in web.requests:
            time.sleep(0.01)
        assert FEED in web.requests  # scanned as soon as the network was back
        assert waits[:2] == [60.0, 60.0]  # not the 15 minute interval
    assert net.asked >= 3


def test_status_needs_the_token(tmp_path: Path) -> None:
    app = create_app(client=FakeWeb().client(), boards=[], config=config(tmp_path), token="t" * 40)
    with TestClient(app) as client:
        assert client.get("/v1/status").status_code == 401
        ok = client.get("/v1/status", headers={"authorization": "Bearer " + "t" * 40})
        assert ok.status_code == 200


def test_the_store_is_untouched_by_an_offline_run(tmp_path: Path) -> None:
    app = create_app(
        client=site().client(), boards=[BOARD], config=config(tmp_path), online=Network(up=False)
    )
    with TestClient(app) as client:
        scan(client)
    store: Any = Store(tmp_path / "scraper.db")
    assert store.last_success() is None
    store.close()
