import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

import httpx2 as httpx
from fastapi import Body, FastAPI, HTTPException

from scraper import __version__, runner
from scraper.boards import default_boards
from scraper.fetch import Http, new_client
from scraper.models import Health, Item, Jobs, Posting, RunRequest, RunStatus

log = logging.getLogger(__name__)


class State:
    """Everything the service remembers. In memory for now. The store comes in Phase 3."""

    def __init__(self, http: Http, boards: list[str]) -> None:
        self.http = http
        self.boards = boards
        self.runs: dict[str, RunStatus] = {}
        self.current: str | None = None
        self.jobs: list[Posting] = []
        self.tasks: set[asyncio.Task[None]] = set()  # keeps running scans from being collected


async def _execute(state: State, run: RunStatus, lines: list[str]) -> None:
    async def progress(done: int, total: int) -> None:
        run.done, run.total = done, total

    try:
        scan = await runner.run(state.http, lines, datetime.now(UTC), progress=progress)
        state.jobs = scan.jobs
        run.checked, run.jobs, run.failed = scan.checked, len(scan.jobs), sorted(scan.failed)
        run.status = "done"
    except Exception as error:
        log.exception("run %s failed", run.id)
        run.status, run.error = "failed", str(error)
    run.finished_at = datetime.now(UTC)
    state.current = None


def create_app(client: httpx.AsyncClient | None = None, boards: list[str] | None = None) -> FastAPI:
    """`client` and `boards` let tests stand in for the internet and the board list."""
    owned = client is None
    http = Http(client or new_client())
    state = State(http, boards if boards is not None else default_boards())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if owned:
            await http.client.aclose()

    app = FastAPI(title="Internly scraper", version=__version__, lifespan=lifespan)

    @app.get("/v1/health")
    def health() -> Health:
        return Health(version=__version__)

    @app.get("/v1/jobs")
    def jobs() -> Jobs:
        return Jobs(jobs=[Item(job=job) for job in state.jobs])

    @app.post("/v1/runs", status_code=202)
    async def start_run(request: Annotated[RunRequest | None, Body()] = None) -> RunStatus:
        if state.current is not None:
            return state.runs[state.current]  # one scan at a time
        lines = request.boards if request and request.boards is not None else state.boards
        run = RunStatus(id=uuid.uuid4().hex, status="running", started_at=datetime.now(UTC))
        state.runs[run.id] = run
        state.current = run.id
        task = asyncio.create_task(_execute(state, run, lines))
        state.tasks.add(task)
        task.add_done_callback(state.tasks.discard)
        return run

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str) -> RunStatus:
        if run_id not in state.runs:
            raise HTTPException(status_code=404, detail="no such run")
        return state.runs[run_id]

    return app


app = create_app()
