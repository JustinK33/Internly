import asyncio
import contextlib
import hmac
import logging
import socket
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

import httpx2 as httpx
from fastapi import Body, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from scraper import __version__, runner, scheduler
from scraper.ats import parse_board
from scraper.boards import default_boards, former_boards
from scraper.config import Config, from_env
from scraper.fetch import Http, Retry, new_client
from scraper.models import (
    Health,
    Jobs,
    RunRequest,
    RunStatus,
    Sources,
    SourcesRequest,
    Stats,
    Status,
)
from scraper.simplify import Feed
from scraper.store import Store

log = logging.getLogger(__name__)


def _set_up_logging() -> None:
    """Show the service's own messages. Under uvicorn nothing else configures logging for them."""
    logger = logging.getLogger("scraper")
    logger.setLevel(logging.INFO)
    if not logging.getLogger().handlers and not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)


ONLINE_HOST = "boards-api.greenhouse.io"
OFFLINE_RETRY = 60.0  # seconds before trying again when there is no network


async def network_up() -> bool:
    """Can a name be looked up? Costs no traffic. It fails after a wake, before Wi-Fi is back."""
    try:
        await asyncio.to_thread(socket.getaddrinfo, ONLINE_HOST, 443)
    except OSError:
        return False
    return True


async def _always() -> bool:
    return True


class State:
    def __init__(
        self,
        http: Http,
        store: Store,
        config: Config,
        online: Callable[[], Awaitable[bool]] = _always,
    ) -> None:
        self.online = online
        self.offline = False
        self.http = http
        self.store = store
        self.config = config
        self.runs: dict[str, RunStatus] = {}  # runs of this process, live while they run
        self.current: RunStatus | None = None
        self.task: asyncio.Task[None] | None = None
        self.last: RunStatus | None = None
        self.started = time.monotonic()


def _retries(state: State) -> int:
    return sum(s.retries for s in state.http.stats.values())


async def _execute(state: State, run: RunStatus, lines: list[str], breaker: bool) -> None:
    async def progress(done: int, total: int) -> None:
        run.done, run.total = done, total

    store = state.store
    began, retries = time.monotonic(), _retries(state)
    state.offline = not await state.online()
    if state.offline:
        # Boards would all fail and the breaker would blame them. Change nothing.
        log.warning("run=%s offline, nothing scanned", run.id)
        run.status, run.finished_at = "offline", datetime.now(UTC)
        state.last, state.current = run, None
        return
    try:
        now = datetime.now(UTC)
        dated = await asyncio.to_thread(store.dated)
        cooling = set(await asyncio.to_thread(store.open_boards, now)) if breaker else set()
        scan = await runner.run(
            state.http,
            lines,
            now,
            dated,
            state.config.concurrency,
            progress=progress,
            skip=cooling,
        )
        applied = await asyncio.to_thread(store.apply, scan.boards, now)
        run.checked, run.jobs, run.failed = scan.checked, len(scan.jobs), sorted(scan.failed)
        run.incomplete, run.skipped = sorted(scan.incomplete), sorted(scan.skipped)
        run.new, run.removed, run.first_scan = applied.new, applied.removed, applied.first_scan
        run.status = "done"
        for result in scan.boards:
            if not result.ok and not result.skipped:
                log.warning("board=%s could not be read", result.line)
            elif result.incomplete:
                log.warning("board=%s postings_unchecked=%d", result.line, result.incomplete)
    except Exception as error:
        log.exception("run %s failed", run.id)
        run.status, run.error = "failed", str(error)
    run.finished_at = datetime.now(UTC)
    log.info(
        "run=%s status=%s boards=%d read=%d failed=%d incomplete=%d skipped=%d jobs=%d new=%d "
        "removed=%d retries=%d duration=%.1fs",
        run.id,
        run.status,
        run.total,
        run.total - len(run.failed) - len(run.skipped) - len(run.incomplete),
        len(run.failed),
        len(run.incomplete),
        len(run.skipped),
        run.jobs,
        run.new,
        run.removed,
        _retries(state) - retries,
        time.monotonic() - began,
    )
    try:
        await asyncio.to_thread(store.save_run, run)
    except Exception:
        log.exception("could not save run %s", run.id)
    state.last = run
    state.current = None


def _begin(state: State, lines: list[str] | None = None, force: bool = False) -> RunStatus:
    """Start a scan, or return the one already running. Only one scan runs at a time.

    Boards cooling down after repeated failures are skipped, unless the caller asks for `force`
    or names the boards itself."""
    if state.current is not None:
        return state.current
    run = RunStatus(id=uuid.uuid4().hex, status="running", started_at=datetime.now(UTC))
    state.runs[run.id] = run
    state.current = run
    scanned = lines if lines is not None else state.store.boards()
    breaker = not force and lines is None
    state.task = asyncio.create_task(_execute(state, run, scanned, breaker))
    return run


def create_app(
    client: httpx.AsyncClient | None = None,
    boards: list[str] | None = None,
    config: Config | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    token: str | None = None,
    online: Callable[[], Awaitable[bool]] | None = None,
) -> FastAPI:
    """`client`, `boards` and `sleep` let tests stand in for the internet, the first-run board list
    and the waits between retries.

    With a `token`, every request must send it as `Authorization: Bearer <token>`. Without one
    there is no check, which is how a service started by hand for development runs."""
    _set_up_logging()
    config = config or from_env()
    config.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(config.db)
    store.seed_boards(boards if boards is not None else default_boards())
    store.migrate_boards(former_boards(), default_boards(), datetime.now(UTC))
    http = Http(
        client or new_client(),
        retry=Retry(attempts=config.retries),
        host_rps=config.host_rps,
        sleep=sleep,
    )
    # A test that supplies its own client has no network to look up, so it counts as online.
    state = State(http, store, config, online or (_always if client is not None else network_up))

    async def scan_once() -> None:
        while True:
            _begin(state)
            if state.task is not None:
                await asyncio.shield(state.task)  # a cancelled scheduler must not cancel the scan
            if not state.offline:
                return
            await sleep(OFFLINE_RETRY)  # no network yet, try again soon and not in 15 minutes

    feed = Feed()

    async def read_simplify() -> None:
        now = datetime.now(UTC)
        result = await feed.read(http, now)
        applied = await asyncio.to_thread(store.apply, [result], now)
        purged = await asyncio.to_thread(store.purge, now)
        if result.ok:
            log.info(
                "simplify listings=%d new=%d removed=%d purged=%d",
                result.checked,
                applied.new,
                applied.removed,
                purged,
            )
        else:
            log.warning("simplify list could not be read")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        timer = None
        if config.interval > 0:
            timer = asyncio.create_task(
                scheduler.loop(scan_once, store.last_success, config.interval)
            )
        simplify = None
        if config.simplify_interval > 0:
            simplify = asyncio.create_task(
                scheduler.loop(
                    read_simplify,
                    lambda: None,  # read at every start: the filters may have changed
                    config.simplify_interval,
                )
            )
        yield
        for task in (timer, simplify, state.task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        if client is None:
            await http.client.aclose()
        store.close()

    app = FastAPI(title="Internly scraper", version=__version__, lifespan=lifespan)

    if token:
        wanted = f"Bearer {token}".encode()

        @app.middleware("http")
        async def require_token(request: Request, call_next: Callable[..., Awaitable[Response]]):  # type: ignore[no-untyped-def]
            given = request.headers.get("authorization", "").encode()
            if not hmac.compare_digest(given, wanted):
                return JSONResponse(
                    {"detail": "unauthorized"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
            return await call_next(request)

    @app.get("/v1/health")
    def health() -> Health:
        return Health(version=__version__)

    @app.get("/v1/jobs")
    def jobs(
        since: datetime | None = None,
        include_removed: Annotated[bool, Query(alias="includeRemoved")] = False,
    ) -> Jobs:
        return Jobs(jobs=store.jobs(since, include_removed))

    def sources_now() -> Sources:
        return Sources(sources=store.sources(), is_default=store.boards() == default_boards())

    @app.get("/v1/sources")
    def get_sources() -> Sources:
        return sources_now()

    @app.put("/v1/sources")
    def put_sources(request: SourcesRequest) -> Sources:
        lines = list(dict.fromkeys(line.strip() for line in request.boards if line.strip()))
        invalid = [line for line in lines if parse_board(line) is None]
        if invalid:
            raise HTTPException(status_code=422, detail={"invalid": invalid})
        store.set_boards(lines, datetime.now(UTC))
        return sources_now()

    @app.post("/v1/runs", status_code=202)
    async def start_run(request: Annotated[RunRequest | None, Body()] = None) -> RunStatus:
        return _begin(state, request.boards if request else None, bool(request and request.force))

    @app.get("/v1/status")
    def status() -> Status:
        run = state.current
        simplify = next((s for s in store.sources() if s.built_in), None)
        return Status(
            running=run is not None,
            done=run.done if run else 0,
            total=run.total if run else 0,
            offline=state.offline,
            last_run=state.last,
            last_success_at=store.last_success(),
            simplify_last_ok=simplify.last_ok if simplify else None,
        )

    @app.get("/v1/stats")
    def stats() -> Stats:
        return Stats(
            uptime_seconds=round(time.monotonic() - state.started, 1),
            hosts=http.snapshot(),
            last_run=state.last,
        )

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str) -> RunStatus:
        run = state.runs.get(run_id) or store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="no such run")
        return run

    return app
