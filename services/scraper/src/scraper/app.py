import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

import httpx2 as httpx
from fastapi import Body, FastAPI, HTTPException, Query

from scraper import __version__, runner, scheduler
from scraper.ats import parse_board
from scraper.boards import default_boards
from scraper.config import Config, from_env
from scraper.fetch import Http, new_client
from scraper.models import (
    Health,
    Jobs,
    RunRequest,
    RunStatus,
    Sources,
    SourcesRequest,
)
from scraper.store import Store

log = logging.getLogger(__name__)


class State:
    def __init__(self, http: Http, store: Store, config: Config) -> None:
        self.http = http
        self.store = store
        self.config = config
        self.runs: dict[str, RunStatus] = {}  # runs of this process, live while they run
        self.current: RunStatus | None = None
        self.task: asyncio.Task[None] | None = None


async def _execute(state: State, run: RunStatus, lines: list[str]) -> None:
    async def progress(done: int, total: int) -> None:
        run.done, run.total = done, total

    store = state.store
    try:
        now = datetime.now(UTC)
        dated = await asyncio.to_thread(store.dated)
        scan = await runner.run(
            state.http, lines, now, dated, state.config.concurrency, progress=progress
        )
        applied = await asyncio.to_thread(store.apply, scan.boards, now)
        run.checked, run.jobs, run.failed = scan.checked, len(scan.jobs), sorted(scan.failed)
        run.new, run.removed, run.first_scan = applied.new, applied.removed, applied.first_scan
        run.status = "done"
    except Exception as error:
        log.exception("run %s failed", run.id)
        run.status, run.error = "failed", str(error)
    run.finished_at = datetime.now(UTC)
    try:
        await asyncio.to_thread(store.save_run, run)
    except Exception:
        log.exception("could not save run %s", run.id)
    state.current = None


def _begin(state: State, lines: list[str] | None = None) -> RunStatus:
    """Start a scan, or return the one already running. Only one scan runs at a time."""
    if state.current is not None:
        return state.current
    run = RunStatus(id=uuid.uuid4().hex, status="running", started_at=datetime.now(UTC))
    state.runs[run.id] = run
    state.current = run
    scanned = lines if lines is not None else state.store.boards()
    state.task = asyncio.create_task(_execute(state, run, scanned))
    return run


def create_app(
    client: httpx.AsyncClient | None = None,
    boards: list[str] | None = None,
    config: Config | None = None,
) -> FastAPI:
    """`client` and `boards` let tests stand in for the internet and the first-run board list."""
    config = config or from_env()
    config.db.parent.mkdir(parents=True, exist_ok=True)
    store = Store(config.db)
    store.seed_boards(boards if boards is not None else default_boards())
    http = Http(client or new_client())
    state = State(http, store, config)

    async def scan_once() -> None:
        _begin(state)
        if state.task is not None:
            await asyncio.shield(state.task)  # a cancelled scheduler must not cancel the scan

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        timer = None
        if config.interval > 0:
            timer = asyncio.create_task(
                scheduler.loop(scan_once, store.last_success, config.interval)
            )
        yield
        for task in (timer, state.task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        if client is None:
            await http.client.aclose()
        store.close()

    app = FastAPI(title="Internly scraper", version=__version__, lifespan=lifespan)

    @app.get("/v1/health")
    def health() -> Health:
        return Health(version=__version__)

    @app.get("/v1/jobs")
    def jobs(
        since: datetime | None = None,
        include_removed: Annotated[bool, Query(alias="includeRemoved")] = False,
    ) -> Jobs:
        return Jobs(jobs=store.jobs(since, include_removed))

    @app.get("/v1/sources")
    def get_sources() -> Sources:
        return Sources(sources=store.sources())

    @app.put("/v1/sources")
    def put_sources(request: SourcesRequest) -> Sources:
        lines = list(dict.fromkeys(line.strip() for line in request.boards if line.strip()))
        invalid = [line for line in lines if parse_board(line) is None]
        if invalid:
            raise HTTPException(status_code=422, detail={"invalid": invalid})
        store.set_boards(lines, datetime.now(UTC))
        return Sources(sources=store.sources())

    @app.post("/v1/runs", status_code=202)
    async def start_run(request: Annotated[RunRequest | None, Body()] = None) -> RunStatus:
        return _begin(state, request.boards if request else None)

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str) -> RunStatus:
        run = state.runs.get(run_id) or store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="no such run")
        return run

    return app
