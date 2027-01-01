"""The visible Chrome the forms are filled in, one tab per application."""

import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import urlsplit

from playwright.async_api import BrowserContext, Error, Page, Playwright, Route, async_playwright

from apply import engine, sites
from apply.answers import learnable
from apply.models import Answer, ApplyRequest, FormField

CAPTCHA = (
    "iframe[src*='recaptcha/api2/bframe'], iframe[src*='hcaptcha.com'][src*='challenge'], "
    "iframe[src*='challenges.cloudflare.com'], "
    # A checkbox to tick. The invisible badge says size=invisible.
    "iframe[src*='recaptcha'][src*='/anchor'][src*='size=normal'], "
    "iframe[src*='recaptcha'][src*='/anchor'][src*='size=compact']"
)


# Signing in and registering are yours. Nothing is typed on a page that does either.
ACCOUNT_PATH = (
    r"(^|[/#_-])(log[-_]?(in|on)|sign[-_]?(in|up|on)|register|registration|create[-_]?account|auth)"
    r"($|[/#?._-])"
)
PASSWORD = (
    "input[type=password], input[autocomplete*=password i], "
    "input[name*=password i], input[id*=password i]"
)
SECRET = f"{PASSWORD}, input[autocomplete=one-time-code]"
# A code emailed to you to prove you are a person. It is yours to read and type.
EMAILED_CODE = re.compile(
    r"(verification|security|confirmation) code (was|has been) sent|enter the \d+.character code",
    re.I,
)
SECRET_LABEL = re.compile(r"pass ?word|passcode|one.time (code|pass)|verification code", re.I)
ONLY_WHO = """() => {
  const boxes = [...document.querySelectorAll("input, select, textarea")].filter(
    (e) => !["hidden", "submit", "button", "checkbox", "image", "reset", "search"].includes(e.type)
      && e.getClientRects().length);
  return boxes.length > 0 && boxes.every((e) => e.type === "email" ||
    /e-?mail|user/i.test(`${e.name} ${e.id} ${e.autocomplete}`));
}"""


class FillError(Exception):
    """The message is shown to the person."""


@dataclass
class Filled:
    fields: list[FormField]
    captcha: bool
    step: str = ""  # which page of a form you step through yourself
    sign_in: bool = False  # the site asks you to sign in before it shows the form


@dataclass
class Look:
    state: Literal["open", "confirmed", "closed"]
    learned: list[Answer]
    captcha: bool = False
    code: bool = False  # it waits for a code that was emailed to you


class Browser(Protocol):
    async def fill(self, run_id: str, request: ApplyRequest) -> Filled: ...
    async def fill_page(self, run_id: str, request: ApplyRequest) -> Filled: ...
    async def look(self, run_id: str) -> Look: ...
    async def submit(self, run_id: str) -> None: ...
    async def close(self, run_id: str) -> None: ...
    def forget(self, run_id: str) -> None: ...
    async def shutdown(self) -> None: ...


@dataclass
class _Tab:
    page: Page
    site: sites.Site
    unknown: set[str]  # labels of questions left for you
    host: str = ""  # of the posting
    popups: list[Page] = field(default_factory=list)  # opened from the tab, oldest first
    files: dict[str, dict[str, bool]] = field(default_factory=dict)  # given, by step

    @property
    def pages(self) -> list[Page]:
        return [p for p in (self.page, *self.popups) if not p.is_closed()]

    def follow(self, page: Page) -> None:
        def opened(new: Page) -> None:
            self.popups.append(new)
            self.follow(new)

        page.on("popup", opened)


async def _step(page: Page, site: sites.Site, host: str) -> sites.Step:
    """The step of the form this page is, or why nothing may be typed on it."""
    parts = urlsplit(page.url)
    at = parts.hostname or ""
    known = at == host or (site.form_hosts and re.fullmatch(site.form_hosts, at))
    if parts.scheme != "https" or not known:
        raise FillError("This page is not on the employer's application site.")
    if (
        re.search(ACCOUNT_PATH, f"{parts.path}#{parts.fragment}", re.IGNORECASE)
        or await page.locator(PASSWORD if site.code_boxes_are_decoys else SECRET).count()
        or await page.get_by_label(SECRET_LABEL).count()
        or await page.evaluate(ONLY_WHO)
    ):
        raise FillError("Sign in yourself and open the application form first.")
    for step in site.steps:
        if re.fullmatch(step.path, parts.path.strip("/")):
            marker = page.locator(step.marker)
            if await marker.count() == 1 and await marker.is_visible():
                return step
    raise FillError("Internly does not know this page. Fill it in yourself.")


async def _walled(page: Page) -> bool:
    """Whether a sign in box stands where the form should be."""
    if await page.locator("input[type=password]").filter(visible=True).count():
        return True
    return bool(await page.evaluate(ONLY_WHO))


async def _asks_for_code(page: Page) -> bool:
    try:
        text = await page.locator("body").inner_text(timeout=2000)
    except Error:  # the page is between two addresses
        return False
    return bool(EMAILED_CODE.search(text))


async def _captcha(page: Page, site: sites.Site) -> bool:
    waiting = f"{CAPTCHA}, {site.captcha}" if site.captcha else CAPTCHA
    return await page.locator(waiting).filter(visible=True).count() > 0


async def _open_step(tab: _Tab) -> tuple[Page, sites.Step]:
    """The page to fill: a step of the form, the one you are looking at before the newest."""
    found: list[tuple[Page, sites.Step]] = []
    refused: FillError | None = None
    for page in reversed(tab.pages):
        try:
            step = await _step(page, tab.site, tab.host)
        except FillError as error:
            refused = refused or error
            continue
        if await page.evaluate("document.visibilityState") == "visible":
            return page, step
        found.append((page, step))
    if found:
        return found[0]
    raise refused or FillError("The tab is closed.")


class Chrome:
    """`dry_run` lets nothing be sent once a form loads, so it can be tried on real postings."""

    def __init__(
        self, profile: Path, headless: bool = False, dry_run: bool = False, settle: float = 2.5
    ) -> None:
        self.profile, self.headless, self.dry_run, self.settle = profile, headless, dry_run, settle
        self._playwright: Playwright | None = None
        self.context: BrowserContext | None = None
        self.tabs: dict[str, _Tab] = {}
        self._loading: set[Page] = set()  # in a dry run, the only tabs that may still send
        self._sealed: BrowserContext | None = None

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
        # Clearing them would sign you out of a form you are in the middle of.
        signed_in = any(tab.site.steps and tab.pages for tab in self.tabs.values())
        if not request.settings.keepCookies and not signed_in:
            await context.clear_cookies()
        page = await context.new_page()
        tab = self.tabs[run_id] = _Tab(page, site, set(), urlsplit(url).hostname or "")
        if site.steps:
            tab.follow(page)
        try:
            if self.dry_run:
                await self._seal(context)
                self._loading.add(page)
            await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
            if site.steps:
                return Filled([], False)  # you sign in, then press Fill this page
            ready = f"{site.ready}, {site.refuse}" if site.refuse else site.ready
            wall = ", input[type=email], input[type=password]" if site.sign_in else ""
            await page.wait_for_selector(ready + wall, state="attached")
            await page.wait_for_timeout(self.settle * 1000)
            if site.sign_in and await _walled(page):
                # From here it is a form you step through: you sign in, then ask for it.
                tab.site = replace(site, steps=(sites.Step(site.sign_in, site.root),))
                tab.host = urlsplit(page.url).hostname or ""  # an employer's own address
                tab.follow(page)
                return Filled([], False, sign_in=True)
            if wall:
                await page.wait_for_selector(ready, state="attached")
            self._loading.discard(page)
            if site.refuse and await page.locator(site.refuse).filter(visible=True).count():
                raise FillError(
                    "This posting asks screening questions first, so apply to it yourself."
                )
            fields = await engine.fill(page, request, site, self.settle, self.dry_run)
        except Error as error:
            raise FillError("The application form could not be opened or read.") from error
        finally:
            self._loading.discard(page)
        # An answer is remembered by its label, so a label also filled elsewhere says too little.
        filled = {f.label for f in fields if f.state == "filled"}
        self.tabs[run_id].unknown = {f.label for f in fields if f.state == "unknown"} - filled
        return Filled(fields, await _captcha(page, site))

    async def fill_page(self, run_id: str, request: ApplyRequest) -> Filled:
        """Fills the empty fields of the step you have open. It presses nothing."""
        tab = self.tabs.get(run_id)
        if tab is None or not tab.site.steps or not tab.pages:
            raise FillError("The tab is closed.")
        try:
            page, step = await _open_step(tab)

            async def check() -> None:
                try:
                    same = await _step(page, tab.site, tab.host) == step
                except FillError:
                    same = False
                if not same:
                    raise FillError("The page changed while it was being filled, so it stopped.")

            press = engine.Press(step, tab.files.setdefault(step.marker, {}), check)
            site = replace(tab.site, root=step.marker)
            fields = await engine.fill(page, request, site, self.settle, self.dry_run, press)
            return Filled(fields, await _captcha(page, site), step.marker)
        except Error as error:
            raise FillError("The page could not be read. Press Fill this page again.") from error

    async def _seal(self, context: BrowserContext) -> None:
        """Routed on the whole browser, so that a new tab cannot send either."""
        if self._sealed is context:
            return
        self._sealed = context

        async def block(route: Route) -> None:
            try:
                page = route.request.frame.page
            except Error:  # the first request of a new tab has no page yet
                page = None
            if route.request.method == "GET" or page in self._loading:
                await route.fallback()
            else:
                await route.abort()

        await context.route("**/*", block)

    async def look(self, run_id: str) -> Look:
        tab = self.tabs.get(run_id)
        if tab is None or not tab.pages:
            return Look("closed", [])
        page = tab.page
        if tab.site.steps:
            # Nothing is learned there, nor taken for a confirmation.
            return Look("open", [], code=await _asks_for_code(tab.pages[-1]))
        try:
            form = await page.locator("input[type=email], input[type=file]").count() > 0
            text = await page.locator("body").inner_text(timeout=2000)
            if sites.confirmed(tab.site, page.url, text, form):
                return Look("confirmed", [])
            learned = [
                Answer(question=c.label, answer=c.value)
                for c in await engine.scan(page, tab.site.root)
                if c.label in tab.unknown
                and c.value.strip()
                and c.kind != "file"
                and learnable(c.question)
            ]
            captcha = await _captcha(page, tab.site)
            code = bool(EMAILED_CODE.search(text))
        except Error:  # the page is between two addresses
            return Look("open", [])
        return Look("open", learned, captcha, code)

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
        for page in tab.pages if tab else []:
            await page.close()

    def forget(self, run_id: str) -> None:
        """The run is over and the tab is yours."""
        self.tabs.pop(run_id, None)

    async def shutdown(self) -> None:
        if self.context:
            await self.context.close()
        if self._playwright:
            await self._playwright.stop()
        self.context, self._playwright = None, None
        self.tabs.clear()
