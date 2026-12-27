"""What happens to a run, from the queue to submitted. The browser only does what it is told."""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from apply import sites
from apply.browser import Browser, FillError
from apply.models import Application, ApplyRequest, Settings
from apply.policy import blockers
from apply.store import Store

log = logging.getLogger("apply")
CONFIRM_WAIT = 60.0  # seconds after clicking submit


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")  # your day, not UTC's


@dataclass
class _Open:
    app: Application
    settings: Settings
    score: int | None
    deadline: float
    submit_at: float | None = None
    clicked_at: float | None = None


class Runner:
    def __init__(
        self, store: Store, browser: Browser, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.store, self.browser, self.clock = store, browser, clock
        self.open: dict[str, _Open] = {}
        self.wake = asyncio.Event()
        self._filling: str | None = None
        self._cancelled: set[str] = set()

    async def work(self) -> None:
        while True:
            try:
                if not await self.fill_next():
                    self.wake.clear()
                    await self.wake.wait()
            except Exception:  # one bad run must not stop the queue
                log.exception("a run failed")

    async def watch(self, every: float = 1.0) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("watching failed")
            await asyncio.sleep(every)

    async def fill_next(self) -> bool:
        claimed = self.store.claim()
        if claimed is None:
            return False
        app, request = claimed
        self._filling = app.id
        try:
            await self._fill(app, request)
        except FillError as error:
            await self._end(app, "failed", str(error))
        except Exception:
            await self._end(app, "failed", "Something went wrong while filling the form.")
            raise
        finally:
            self._filling = None
        return True

    async def _fill(self, app: Application, request: ApplyRequest) -> None:
        settings = request.settings
        if settings.paused:
            raise FillError("Auto fill is paused.")
        filled = await self.browser.fill(app.id, request)
        if app.id in self._cancelled:
            await self.browser.close(app.id)
            return
        app.fields = filled.fields
        missing = [f for f in filled.fields if f.state == "unknown" and f.required]
        if missing and settings.unknownRequired == "cancel":
            await self._end(app, "cancelled", "A required question had no answer.")
            return
        optional = any(f.state == "unknown" and not f.required for f in filled.fields)
        ask = settings.unknownOptional == "ask" and optional
        app.status = "needs_you" if missing or ask or filled.captcha else "ready"
        app.message = "Check the form in Chrome and press Submit."
        entry = _Open(app, settings, request.score, self.clock() + settings.waitMinutes * 60)
        if settings.mode == "submit":
            app.blockers = self._blockers(entry, filled.captcha)
            if not app.blockers and not ask:
                app.status = "countdown"
                app.message = "Submitting soon."
                entry.submit_at = self.clock() + settings.countdown
        self.open[app.id] = entry
        self.store.save(app)

    def _blockers(self, entry: _Open, captcha: bool) -> list[str]:
        reasons = blockers(
            entry.settings,
            entry.app.site,
            entry.app.fields,
            entry.score,
            self.store.auto_today(today()),
            captcha,
        )
        if any(f.source == "site" for f in entry.app.fields):
            reasons.append("The site filled in something itself. Check it.")
        return reasons

    async def tick(self) -> None:
        for run_id, entry in list(self.open.items()):
            await self._step(run_id, entry)

    async def _step(self, run_id: str, entry: _Open) -> None:
        app = entry.app
        before = app.model_dump_json()
        look = await self.browser.look(run_id)
        if run_id not in self.open:  # cancelled while we were looking
            return
        now = self.clock()
        if look.state == "closed":
            message = "You closed the tab."
            if entry.clicked_at is not None:
                message = "The tab closed before a confirmation appeared."
            await self._end(app, "cancelled", message)
            return
        if look.state == "confirmed":
            app.auto = entry.clicked_at is not None
            await self._end(
                app, "submitted", "Application submitted.", close=not entry.settings.keepBrowserOpen
            )
            return
        app.learned = look.learned or app.learned
        if entry.submit_at is not None and now >= entry.submit_at:
            entry.submit_at = None
            # Things may have changed during the countdown.
            app.blockers = self._blockers(entry, look.captcha)
            if app.blockers:
                app.status, app.message = "needs_you", "Not submitted. Check the form."
            else:
                await self._submit(run_id, entry)
        elif entry.clicked_at is not None and now - entry.clicked_at > CONFIRM_WAIT:
            app.status = "needs_you"
            app.message = "Submit was clicked but no confirmation appeared. Check the tab."
        elif entry.clicked_at is None and now >= entry.deadline:
            await self._end(app, "cancelled", "Timed out waiting for you.")
            return
        if app.model_dump_json() != before:
            self.store.save(app)

    async def _submit(self, run_id: str, entry: _Open) -> None:
        # Counted and marked before the click, so it can never be clicked a second time.
        self.store.count_auto(today())
        entry.clicked_at = self.clock()
        entry.app.status, entry.app.message = "ready", "Submitted, waiting for the confirmation."
        try:
            await self.browser.submit(run_id)
        except FillError as error:
            entry.app.status, entry.app.message = "needs_you", str(error)

    def view(self, run_id: str) -> Application | None:
        entry = self.open.get(run_id)
        if entry is None:
            return self.store.get(run_id)
        left = None if entry.submit_at is None else max(0, round(entry.submit_at - self.clock()))
        return entry.app.model_copy(update={"submitInSeconds": left})

    def hold(self, run_id: str) -> Application | None:
        entry = self.open.get(run_id)
        if entry and entry.submit_at is not None:
            entry.submit_at = None
            entry.app.status, entry.app.message = "ready", "Stopped. Press Submit yourself."
            entry.app.blockers = ["You stopped the countdown."]
            self.store.save(entry.app)
        return self.view(run_id)

    async def cancel(self, run_id: str) -> None:
        if run_id == self._filling:
            self._cancelled.add(run_id)
        entry = self.open.pop(run_id, None)
        # A submitted tab left open for you stays open.
        if entry is not None:
            await self.browser.close(run_id)
        self.store.delete(run_id)

    async def _end(self, app: Application, status: str, message: str, close: bool = True) -> None:
        final = app.model_copy(update={"status": status, "message": message})
        self.open.pop(app.id, None)
        if close:
            await self.browser.close(app.id)
        self.store.save(Application.model_validate(final.model_dump()))

    def submit_supported(self, url: str, source: str) -> str | None:
        found = sites.match(url, source)
        return found[0].name if found else None
