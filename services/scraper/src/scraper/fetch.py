"""HTTP for the adapters: timeouts, redirects and a cap on concurrent requests per host."""

import asyncio
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx2 as httpx

FEED_TIMEOUT = 18  # seconds, same as Scanner.fetch
PAGE_TIMEOUT = 16  # seconds, same as Scanner.verify


class FeedError(Exception):
    pass


@dataclass
class Page:
    status: int
    url: str  # after redirects
    body: bytes


class Http:
    def __init__(self, client: httpx.AsyncClient, per_host: int = 8) -> None:
        self.client = client
        self.per_host = per_host
        self._gates: dict[str, asyncio.Semaphore] = {}

    def _gate(self, url: str) -> asyncio.Semaphore:
        host = urlsplit(url).netloc
        return self._gates.setdefault(host, asyncio.Semaphore(self.per_host))

    async def fetch(self, url: str) -> bytes:
        """The body of a successful response. Anything else raises FeedError."""
        try:
            async with self._gate(url):
                response = await self.client.get(url, timeout=FEED_TIMEOUT)
        except httpx.HTTPError as error:
            raise FeedError(f"{url}: {error}") from error
        if not response.is_success or not response.content:
            raise FeedError(f"{url}: status {response.status_code}")
        return response.content

    async def page(self, url: str) -> Page | None:
        """Any response, for checking that a posting is live. None if the request failed."""
        try:
            async with self._gate(url):
                response = await self.client.get(url, timeout=PAGE_TIMEOUT)
        except httpx.HTTPError:
            return None
        return Page(response.status_code, str(response.url), response.content)


def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(follow_redirects=True)
