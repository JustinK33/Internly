"""The visible Chrome the forms are filled in, one tab per application."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from playwright.async_api import BrowserContext, Error, Page, Playwright, Route, async_playwright

from apply import engine, sites
from apply.models import Answer, ApplyRequest, FormField

CAPTCHA = (
    "iframe[src*='recaptcha/api2/bframe'], iframe[src*='hcaptcha.com'][src*='challenge'], "
    "iframe[src*='challenges.cloudflare.com']"
)


class FillError(Exception):
    """The message is shown to the person."""


@dataclass
class Filled:
    fields: list[FormField]
    captcha: bool


@dataclass
class Look:
    state: Literal["open", "confirmed", "closed"]
    learned: list[Answer]
    captcha: bool = False


class Browser(Protocol):
    async def fill(self, run_id: str, request: ApplyRequest) -> Filled: ...
    async def look(self, run_id: str) -> Look: ...
    async def submit(self, run_id: str) -> None: ...
    async def close(self, run_id: str) -> None: ...
    async def shutdown(self) -> None: ...


@dataclass
class _Tab:
    page: Page
    site: sites.Site
    unknown: set[str]  # labels of questions left for you


async def _block_sending(route: Route) -> None:
    if route.request.method == "GET":
        await route.fallback()
    else:
        await route.abort()


class Chrome:
    """`dry_run` lets nothing be sent once a form loads, so it can be tried on real postings."""

    def __init__(
        self, profile: Path, headless: bool = False, dry_run: bool = False, settle: float = 2.5
    ) -> None:
        self.profile, self.headless, self.dry_run, self.settle = profile, headless, dry_run, settle
        self._playwright: Playwright | None = None
        self.context: BrowserContext | None = None
        self.tabs: dict[str, _Tab] = {}

    async def open(self) -> BrowserContext:
        if self.context:
            return self.context
        if self._playwright is None:
            self._playwright = await async_playwright().start()
        self.profile.mkdir(parents=True, exist_ok=True)
        os.chmod(self.profile, 0o700)
        try:
            context = await self._playwright.chromium.launch_persistent_context(
                str(self.profile), channel="chrome", headless=self.headless, no_viewport=True
            )
        except Error as error:
            if "not found" in str(error).lower() or "executable" in str(error).lower():
                raise FillError("Google Chrome is needed for auto fill.") from error
            raise FillError("Chrome could not be started.") from error

        def gone(_: BrowserContext) -> None:  # you quit the browser
            self.context = None

        context.on("close", gone)
        self.context = context
        return context

    async def fill(self, run_id: str, request: ApplyRequest) -> Filled:
        found = sites.match(request.job.url, request.job.source)
        if found is None:
            raise FillError("Auto fill does not support this site yet.")
        site, url = found
        context = await self.open()
        if not request.settings.keepCookies:
            await context.clear_cookies()
        page = await context.new_page()
        self.tabs[run_id] = _Tab(page, site, set())
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            await page.wait_for_selector("input[type=file], input[type=email]", state="attached")
            await page.wait_for_timeout(self.settle * 1000)
            if self.dry_run:
                await page.route("**/*", _block_sending)
            fields = await engine.fill(page, request, self.settle)
        except Error as error:
            raise FillError("The application form could not be opened or read.") from error
        self.tabs[run_id].unknown = {f.label for f in fields if f.state == "unknown"}
        return Filled(fields, await page.locator(CAPTCHA).filter(visible=True).count() > 0)

    async def look(self, run_id: str) -> Look:
        tab = self.tabs.get(run_id)
        if tab is None or tab.page.is_closed():
            return Look("closed", [])
        page = tab.page
        try:
            form = await page.locator("input[type=email], input[type=file]").count() > 0
            text = await page.locator("body").inner_text(timeout=2000)
            if sites.confirmed(tab.site, page.url, text, form):
                return Look("confirmed", [])
            learned = [
                Answer(question=c.label, answer=c.value)
                for c in await engine.scan(page)
                if c.label in tab.unknown and c.value.strip() and c.kind != "file"
            ]
            captcha = await page.locator(CAPTCHA).filter(visible=True).count() > 0
        except Error:  # the page is between two addresses
            return Look("open", [])
        return Look("open", learned, captcha)

    async def submit(self, run_id: str) -> None:
        if self.dry_run:
            raise FillError("This is a dry run, nothing is sent.")
        tab = self.tabs[run_id]
        try:
            await tab.page.locator(tab.site.submit).first.click(timeout=5000)
        except Error as error:
            raise FillError("The submit button could not be clicked.") from error

    async def close(self, run_id: str) -> None:
        tab = self.tabs.pop(run_id, None)
        if tab and not tab.page.is_closed():
            await tab.page.close()

    async def shutdown(self) -> None:
        if self.context:
            await self.context.close()
        if self._playwright:
            await self._playwright.stop()
        self.context, self._playwright = None, None
        self.tabs.clear()
