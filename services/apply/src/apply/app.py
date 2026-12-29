"""The API. It only queues and reports, the runner does the work."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from internly_common.auth import require_token

from apply import __version__, sites
from apply.browser import Browser, Chrome
from apply.models import Application, ApplyRequest
from apply.runner import Runner
from apply.store import Store


def create_app(
    db: Path, browser: Browser | None = None, token: str | None = None, watch_every: float = 1.0
) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    store = Store(db)
    store.recover()
    driver = browser or Chrome(db.parent / "apply-browser")
    runner = Runner(store, driver)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        tasks = [asyncio.create_task(runner.work()), asyncio.create_task(runner.watch(watch_every))]
        yield
        runner.stop()
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await driver.shutdown()
        store.close()

    app = FastAPI(title="Internly apply", version=__version__, lifespan=lifespan)
    app.state.runner = runner
    if token:
        require_token(app, token)

    @app.get("/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    def found(run: Application | None) -> Application:
        if run is None:
            raise HTTPException(404, "no such application")
        return run

    @app.post("/v1/applications", status_code=202)
    async def add(request: ApplyRequest) -> Application:
        match = sites.match(request.job.url, request.job.source)
        if match is None:
            raise HTTPException(422, "Auto fill does not support this site yet.")
        run = store.add(request, match[0].name)
        runner.wake.set()
        return run

    # Async so the runner's memory is only ever touched from the event loop.
    @app.get("/v1/applications/{run_id}")
    async def get(run_id: str) -> Application:
        return found(runner.view(run_id))

    @app.post("/v1/applications/{run_id}/hold")
    async def hold(run_id: str) -> Application:
        return found(runner.hold(run_id))

    @app.post("/v1/applications/{run_id}/applied")
    async def applied(run_id: str) -> Application:
        return found(await runner.applied(run_id))

    @app.post("/v1/applications/{run_id}/fill", status_code=202)
    async def fill_page(run_id: str) -> Application:
        if run := runner.fill_page(run_id):
            return run
        found(runner.view(run_id))
        raise HTTPException(409, "This application cannot be filled page by page.")

    @app.delete("/v1/applications/{run_id}", status_code=204)
    async def cancel(run_id: str) -> None:
        await runner.cancel(run_id)

    return app
