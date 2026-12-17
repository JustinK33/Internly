"""HTTP for the adapters: timeouts, retries, and being polite to each host.

- A request that times out, cannot connect, or gets 429, 500, 502, 503 or 504 is tried again.
  It waits a random time that grows with each try, or what the host's `Retry-After` says, within
  a limit. Any other answer, including 404, is an answer and is not retried.
- Requests to one host are spaced out, and a host that answers 429 is slowed down for good.
- A host that keeps failing gets one try per request instead of three until it answers again.
- Counters per host are kept for `GET /v1/stats`.
"""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx2 as httpx

FEED_TIMEOUT = 18  # seconds, same as Scanner.fetch
PAGE_TIMEOUT = 16  # seconds, same as Scanner.verify

RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
STREAK_LIMIT = 5  # failed requests in a row before a host stops getting retries
MAX_INTERVAL = 2.0  # seconds between requests to a host, however often it throttles us


class FeedError(Exception):
    """A request that did not give a usable answer.

    `transient` is True when the host may answer next time (no response, throttled, server error),
    and False when it answered and the answer is a no (404, say).
    """

    def __init__(self, message: str, transient: bool = False) -> None:
        super().__init__(message)
        self.transient = transient


@dataclass
class Page:
    status: int
    url: str  # after redirects
    body: bytes


@dataclass(frozen=True)
class Retry:
    attempts: int = 3  # tries per request, the first included
    base: float = 0.5  # seconds: the first wait is up to this, then twice that, and so on
    cap: float = 8.0  # longest wait we choose ourselves
    retry_after_cap: float = 30.0  # longest wait we accept from a host


@dataclass
class HostStats:
    interval: float  # seconds between request starts
    next_at: float = 0.0
    streak: int = 0  # failed requests in a row
    requests: int = 0
    retries: int = 0
    throttled: int = 0  # 429
    server_errors: int = 0  # 500, 502, 503, 504
    timeouts: int = 0
    failures: int = 0  # calls that failed even after retries


def _retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header, which is a number of seconds or a date. None if bad."""
    if not value or not value.strip():
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - datetime.now(UTC)).total_seconds()
    return seconds if seconds >= 0 else None


class Http:
    def __init__(
        self,
        client: httpx.AsyncClient,
        per_host: int = 8,
        retry: Retry = Retry(),  # noqa: B008
        host_rps: float = 10.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        rand: Callable[[], float] = random.random,
    ) -> None:
        self.client = client
        self.per_host = per_host
        self.retry = retry
        self.base_interval = 1 / host_rps if host_rps > 0 else 0.0  # 0 means no spacing
        self._sleep, self._clock, self._rand = sleep, clock, rand
        self._gates: dict[str, asyncio.Semaphore] = {}
        self.stats: dict[str, HostStats] = {}

    def _gate(self, url: str) -> asyncio.Semaphore:
        host = urlsplit(url).netloc
        return self._gates.setdefault(host, asyncio.Semaphore(self.per_host))

    def _host(self, url: str) -> HostStats:
        host = urlsplit(url).netloc
        if host not in self.stats:
            self.stats[host] = HostStats(interval=self.base_interval)
        return self.stats[host]

    def snapshot(self) -> dict[str, dict[str, int]]:
        return {
            host: {
                "requests": s.requests,
                "retries": s.retries,
                "throttled": s.throttled,
                "server_errors": s.server_errors,
                "timeouts": s.timeouts,
                "failures": s.failures,
            }
            for host, s in self.stats.items()
        }

    async def _wait_turn(self, host: HostStats) -> None:
        if host.interval <= 0:
            return
        now = self._clock()
        start = max(now, host.next_at)
        host.next_at = start + host.interval
        if start > now:
            await self._sleep(start - now)

    def _delay(self, failed_attempts: int, response: httpx.Response | None) -> float:
        if response is not None:
            asked = _retry_after(response.headers.get("retry-after"))
            if asked is not None:
                return min(asked, self.retry.retry_after_cap)
        ceiling = min(self.retry.cap, self.retry.base * 2**failed_attempts)
        return self._rand() * ceiling

    async def _get(
        self, url: str, timeout: float, headers: dict[str, str] | None = None
    ) -> httpx.Response:
        """The final response. Raises FeedError if there was none, after the tries are used up."""
        host = self._host(url)
        attempts = self.retry.attempts if host.streak < STREAK_LIMIT else 1
        reason = "no response"
        response: httpx.Response | None = None
        for attempt in range(attempts):
            await self._wait_turn(host)
            host.requests += 1
            response = None
            try:
                async with self._gate(url):
                    response = await self.client.get(url, timeout=timeout, headers=headers)
            except httpx.HTTPError as error:
                reason = str(error) or type(error).__name__
                if isinstance(error, httpx.TimeoutException):
                    host.timeouts += 1
            else:
                if response.status_code not in RETRY_STATUS:
                    host.streak = 0
                    return response
                reason = f"status {response.status_code}"
                if response.status_code == 429:
                    host.throttled += 1
                    if self.base_interval > 0:
                        host.interval = min(MAX_INTERVAL, host.interval * 2)
                else:
                    host.server_errors += 1
            host.streak += 1
            if attempt + 1 < attempts:
                host.retries += 1
                await self._sleep(self._delay(attempt, response))
        host.failures += 1
        if response is not None:
            return response  # the last answer was a throttle or a server error
        raise FeedError(f"{url}: {reason}", transient=True)

    async def fetch(self, url: str) -> bytes:
        """The body of a successful response. Anything else raises FeedError."""
        response = await self._get(url, FEED_TIMEOUT)
        if not response.is_success or not response.content:
            raise FeedError(
                f"{url}: status {response.status_code}",
                transient=response.status_code in RETRY_STATUS,
            )
        return response.content

    async def fetch_if_changed(
        self, url: str, etag: str | None, timeout: float = FEED_TIMEOUT
    ) -> tuple[bytes | None, str | None]:
        """The body and its ETag, or (None, etag) when the server says nothing changed."""
        response = await self._get(url, timeout, {"if-none-match": etag} if etag else None)
        if response.status_code == 304 and etag:
            return None, etag
        if not response.is_success or not response.content:
            raise FeedError(
                f"{url}: status {response.status_code}",
                transient=response.status_code in RETRY_STATUS,
            )
        return response.content, response.headers.get("etag")

    async def page(self, url: str) -> Page | None:
        """Any final response, for checking that a posting is live. None if nothing answered.

        A throttled or failing host still gives a Page, with its 429 or 5xx status, so the caller
        can tell "could not check" from "the posting is gone".
        """
        try:
            response = await self._get(url, PAGE_TIMEOUT)
        except FeedError:
            return None
        return Page(response.status_code, str(response.url), response.content)


def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(follow_redirects=True)
