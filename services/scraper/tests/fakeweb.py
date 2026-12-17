"""An in-memory stand-in for the ATS sites, shared by the adapter, runner and API tests."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2 as httpx

from scraper.fetch import Http, Retry

LIVE_PAGE = b"<html>" + b"open for applications " * 40 + b"</html>"


class FakeWeb:
    """Serves canned responses by URL and records every request."""

    def __init__(self, delay: float = 0) -> None:
        self.routes: dict[str, Callable[[], httpx.Response]] = {}
        self.requests: list[str] = []
        self.delay = delay  # seconds each request takes, so overlapping requests can be counted
        self.inflight = 0
        self.max_inflight = 0
        self.waits: list[float] = []  # how long retries would have waited

    def json(self, url: str, body: Any) -> None:  # noqa: ANN401
        self.routes[url] = lambda: httpx.Response(200, content=json.dumps(body).encode())

    def page(self, url: str, body: bytes = LIVE_PAGE, status: int = 200) -> None:
        self.routes[url] = lambda: httpx.Response(status, content=body)

    def down(self, url: str) -> None:
        """The connection fails every time, as when the host is unreachable."""

        def refuse() -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        self.routes[url] = refuse

    def redirect(self, url: str, to: str) -> None:
        self.routes[url] = lambda: httpx.Response(302, headers={"location": to})

    def client(self) -> httpx.AsyncClient:
        async def handle(request: httpx.Request) -> httpx.Response:
            url = str(request.url).split("#")[0]
            self.requests.append(url)
            self.inflight += 1
            self.max_inflight = max(self.max_inflight, self.inflight)
            try:
                if self.delay:
                    await asyncio.sleep(self.delay)
                route = self.routes.get(url)
                return route() if route else httpx.Response(404, content=b"not found")
            finally:
                self.inflight -= 1

        return httpx.AsyncClient(transport=httpx.MockTransport(handle), follow_redirects=True)

    def http(self) -> Http:
        async def no_wait(seconds: float) -> None:  # retries must not slow the tests down
            self.waits.append(seconds)

        return Http(self.client(), retry=Retry(attempts=2), host_rps=0, sleep=no_wait)
