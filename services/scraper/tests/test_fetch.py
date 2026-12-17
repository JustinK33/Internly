import asyncio
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest

from scraper.fetch import FeedError, Http, Retry

URL = "https://boards-api.greenhouse.io/v1/boards/a/jobs"
OTHER = "https://api.lever.co/v0/postings/a"


class Clock:
    """Time that only moves when something sleeps, so tests do not wait."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


Outcome = httpx.Response | Exception


class Server:
    """Answers each URL from a list of outcomes in order. The last one repeats."""

    def __init__(self, **by_url: list[Outcome]) -> None:
        self.script: dict[str, list[Outcome]] = {u.replace("__", ""): o for u, o in by_url.items()}
        self.requests: list[str] = []

    def on(self, url: str, *outcomes: Outcome) -> None:
        self.script[url] = list(outcomes)

    def client(self) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            self.requests.append(url)
            outcomes = self.script.get(url, [httpx.Response(404, content=b"no")])
            outcome = outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return httpx.AsyncClient(transport=httpx.MockTransport(handle), follow_redirects=True)


def ok(body: bytes = b"[]") -> httpx.Response:
    return httpx.Response(200, content=body)


def status(code: int, **headers: str) -> httpx.Response:
    return httpx.Response(code, content=b"x", headers=headers)


def make(
    server: Server,
    clock: Clock,
    rps: float = 0,
    attempts: int = 3,
    rand: Callable[[], float] = lambda: 1.0,
) -> Http:
    return Http(
        server.client(),
        retry=Retry(attempts=attempts),
        host_rps=rps,
        sleep=clock.sleep,
        clock=clock,
        rand=rand,
    )


def run(coro: Any) -> Any:  # noqa: ANN401
    return asyncio.run(coro)


# Retrying


def test_a_429_is_retried_and_then_succeeds() -> None:
    server = Server()
    server.on(URL, status(429), ok(b"[1]"))
    assert run(make(server, Clock()).fetch(URL)) == b"[1]"
    assert len(server.requests) == 2


@pytest.mark.parametrize("failure", [httpx.ReadTimeout("slow"), httpx.ConnectError("refused")])
def test_a_network_failure_is_retried(failure: Exception) -> None:
    server = Server()
    server.on(URL, failure, ok())
    assert run(make(server, Clock()).fetch(URL)) == b"[]"
    assert len(server.requests) == 2


@pytest.mark.parametrize("code", [500, 502, 503, 504])
def test_server_errors_are_retried_up_to_the_limit_then_fail(code: int) -> None:
    server = Server()
    server.on(URL, status(code))
    with pytest.raises(FeedError):
        run(make(server, Clock()).fetch(URL))
    assert len(server.requests) == 3


@pytest.mark.parametrize("code", [400, 401, 403, 404, 410])
def test_other_client_errors_are_answers_and_not_retried(code: int) -> None:
    server = Server()
    server.on(URL, status(code))
    with pytest.raises(FeedError):
        run(make(server, Clock()).fetch(URL))
    assert len(server.requests) == 1


def test_the_attempt_limit_is_configurable() -> None:
    server = Server()
    server.on(URL, status(503))
    with pytest.raises(FeedError):
        run(make(server, Clock(), attempts=5).fetch(URL))
    assert len(server.requests) == 5
    server.requests.clear()
    with pytest.raises(FeedError):
        run(make(server, Clock(), attempts=1).fetch(URL))
    assert len(server.requests) == 1


# Waiting between tries


def test_backoff_grows_and_stays_inside_the_jitter_bounds() -> None:
    server = Server()
    server.on(URL, status(503), status(503), status(503), status(503), status(503), ok())
    clock = Clock()
    run(make(server, clock, attempts=6, rand=lambda: 1.0).fetch(URL))
    assert clock.sleeps == [0.5, 1.0, 2.0, 4.0, 8.0]  # base 0.5 doubling, capped at 8
    server.on(URL, status(503), status(503), ok())
    clock = Clock()
    run(make(server, clock, rand=lambda: 0.0).fetch(URL))
    assert clock.sleeps == [0.0, 0.0]  # full jitter can wait nothing at all


def test_backoff_never_exceeds_the_cap() -> None:
    server = Server()
    server.on(URL, *[status(503)] * 9, ok())
    clock = Clock()
    run(make(server, clock, attempts=10, rand=lambda: 1.0).fetch(URL))
    assert max(clock.sleeps) == 8.0


def test_retry_after_seconds_is_honored() -> None:
    server = Server()
    server.on(URL, status(429, **{"retry-after": "3"}), ok())
    clock = Clock()
    run(make(server, clock).fetch(URL))
    assert clock.sleeps == [3.0]


def test_retry_after_is_capped() -> None:
    server = Server()
    server.on(URL, status(429, **{"retry-after": "99999"}), ok())
    clock = Clock()
    run(make(server, clock).fetch(URL))
    assert clock.sleeps == [30.0]


@pytest.mark.parametrize("junk", ["soon", "", "-5"])
def test_a_bad_retry_after_falls_back_to_backoff(junk: str) -> None:
    server = Server()
    server.on(URL, status(503, **{"retry-after": junk}), ok())
    clock = Clock()
    run(make(server, clock, rand=lambda: 1.0).fetch(URL))
    assert clock.sleeps == [0.5]


def test_retry_after_as_a_date_in_the_far_future_is_capped() -> None:
    server = Server()
    server.on(URL, status(429, **{"retry-after": "Fri, 31 Dec 2999 23:59:59 GMT"}), ok())
    clock = Clock()
    run(make(server, clock).fetch(URL))
    assert clock.sleeps == [30.0]


# Pages (the live check)


def test_page_returns_any_final_answer_without_retrying_an_answer() -> None:
    server = Server()
    server.on(URL, status(404))
    page = run(make(server, Clock()).page(URL))
    assert page is not None and page.status == 404 and len(server.requests) == 1


def test_page_retries_a_throttled_answer_and_reports_it_if_it_stays() -> None:
    server = Server()
    server.on(URL, status(503))
    page = run(make(server, Clock()).page(URL))
    assert page is not None and page.status == 503 and len(server.requests) == 3


def test_page_is_none_when_the_network_keeps_failing() -> None:
    server = Server()
    server.on(URL, httpx.ReadTimeout("slow"))
    assert run(make(server, Clock()).page(URL)) is None
    assert len(server.requests) == 3


# Spacing requests to a host


def test_requests_to_one_host_are_spaced_out() -> None:
    server = Server()
    server.on(URL, ok())
    clock = Clock()
    http = make(server, clock, rps=10)

    async def burst() -> None:
        await asyncio.gather(*(http.fetch(URL) for _ in range(5)))

    start = clock.now
    run(burst())
    assert clock.now - start == pytest.approx(0.4)  # five requests, four gaps of 0.1s


def test_hosts_do_not_wait_for_each_other() -> None:
    server = Server()
    server.on(URL, ok())
    server.on(OTHER, ok())
    clock = Clock()
    http = make(server, clock, rps=10)

    async def two() -> None:
        await asyncio.gather(http.fetch(URL), http.fetch(OTHER))

    run(two())
    assert clock.sleeps == []


def test_a_throttled_host_is_slowed_down_for_good() -> None:
    server = Server()
    server.on(URL, status(429), ok())
    clock = Clock()
    http = make(server, clock, rps=10, rand=lambda: 0.0)

    async def go() -> None:
        await http.fetch(URL)  # 429 then ok: the gap between them is now 0.2s
        server.on(URL, ok())
        clock.sleeps.clear()
        before = clock.now
        await http.fetch(URL)
        await http.fetch(URL)
        assert clock.now - before == pytest.approx(0.4)  # two requests, each 0.2s after the last
        assert http.stats["boards-api.greenhouse.io"].interval == pytest.approx(0.2)

    run(go())


def test_the_slowdown_has_a_ceiling() -> None:
    server = Server()
    server.on(URL, *[status(429)] * 12, ok())
    clock = Clock()
    http = make(server, clock, rps=10, attempts=13, rand=lambda: 0.0)
    run(http.fetch(URL))
    assert http.stats[next(iter(http.stats))].interval == 2.0  # reached, and never beyond


# After repeated failures


def test_a_host_that_keeps_failing_stops_getting_retries_until_it_answers() -> None:
    server = Server()
    server.on(URL, status(503))
    http = make(server, Clock())
    for _ in range(2):  # 2 calls x 3 attempts = 6 failed requests: past the streak limit
        with pytest.raises(FeedError):
            run(http.fetch(URL))
    server.requests.clear()
    with pytest.raises(FeedError):
        run(http.fetch(URL))
    assert len(server.requests) == 1  # one probe, no retries

    server.on(URL, ok())
    assert run(http.fetch(URL)) == b"[]"  # the probe succeeds and retries are back
    server.on(URL, status(503), ok())
    server.requests.clear()
    assert run(http.fetch(URL)) == b"[]"
    assert len(server.requests) == 2


# Counters


def test_counters_per_host() -> None:
    server = Server()
    server.on(URL, status(429), httpx.ReadTimeout("slow"), status(503), ok())
    http = make(server, Clock(), attempts=4)
    run(http.fetch(URL))
    stats = http.snapshot()["boards-api.greenhouse.io"]
    assert stats == {
        "requests": 4,
        "retries": 3,
        "throttled": 1,
        "server_errors": 1,
        "timeouts": 1,
        "failures": 0,
    }
    server.on(URL, status(503))
    with pytest.raises(FeedError):
        run(http.fetch(URL))
    assert http.snapshot()["boards-api.greenhouse.io"]["failures"] == 1
