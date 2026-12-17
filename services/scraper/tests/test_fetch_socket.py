"""The retry logic over a real socket, against a server that misbehaves on purpose."""

import asyncio
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx2 as httpx
import pytest

from scraper import fetch
from scraper.fetch import FeedError, Http, Retry


class Misbehaving(BaseHTTPRequestHandler):
    # path -> list of (status, headers, delay). The last entry repeats.
    script: dict[str, list[tuple[int, dict[str, str], float]]] = {}
    hits: dict[str, int] = {}

    def do_GET(self) -> None:  # noqa: N802
        path = self.path
        Misbehaving.hits[path] = Misbehaving.hits.get(path, 0) + 1
        steps = Misbehaving.script.get(path, [(404, {}, 0)])
        status, headers, delay = steps[min(Misbehaving.hits[path], len(steps)) - 1]
        time.sleep(delay)
        body = b'{"ok": true}' if status == 200 else b"no"
        try:
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the client gave up on a slow answer

    def log_message(self, *args: Any) -> None:  # noqa: ANN401
        pass


@pytest.fixture
def server() -> Iterator[str]:
    Misbehaving.script, Misbehaving.hits = {}, {}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Misbehaving)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def make(waits: list[float]) -> Http:
    async def record(seconds: float) -> None:
        waits.append(seconds)

    return Http(httpx.AsyncClient(), retry=Retry(attempts=3), host_rps=0, sleep=record)


def test_throttling_and_server_errors_are_ridden_out_over_a_real_connection(server: str) -> None:
    Misbehaving.script["/feed"] = [(429, {"retry-after": "2"}, 0), (503, {}, 0), (200, {}, 0)]
    waits: list[float] = []
    assert asyncio.run(make(waits).fetch(server + "/feed")) == b'{"ok": true}'
    assert Misbehaving.hits["/feed"] == 3
    assert waits[0] == 2.0  # the server's own Retry-After
    assert 0 <= waits[1] <= 1.0  # then our backoff


def test_a_missing_page_is_an_answer_not_a_reason_to_retry(server: str) -> None:
    waits: list[float] = []
    with pytest.raises(FeedError) as caught:
        asyncio.run(make(waits).fetch(server + "/gone"))
    assert not caught.value.transient
    assert Misbehaving.hits["/gone"] == 1 and waits == []


def test_a_server_that_stays_down_fails_after_the_limit_and_says_it_is_transient(
    server: str,
) -> None:
    Misbehaving.script["/feed"] = [(503, {}, 0)]
    with pytest.raises(FeedError) as caught:
        asyncio.run(make([]).fetch(server + "/feed"))
    assert caught.value.transient and Misbehaving.hits["/feed"] == 3


def test_a_refused_connection_is_retried_and_then_reported() -> None:
    http = make([])
    with pytest.raises(FeedError) as caught:
        asyncio.run(http.fetch("http://127.0.0.1:9/feed"))  # nothing listens on the discard port
    assert caught.value.transient
    assert http.snapshot()["127.0.0.1:9"]["requests"] == 3


def test_a_slow_answer_times_out_and_is_retried(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fetch, "FEED_TIMEOUT", 0.2)
    Misbehaving.script["/feed"] = [(200, {}, 0.8), (200, {}, 0)]
    http = make([])
    assert asyncio.run(http.fetch(server + "/feed")) == b'{"ok": true}'
    host = http.snapshot()[server.removeprefix("http://")]
    assert host["timeouts"] == 1 and host["retries"] == 1
