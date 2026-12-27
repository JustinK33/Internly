"""The three job sites, served in place of the real ones. Counts what gets submitted."""

from pathlib import Path

from playwright.async_api import BrowserContext, Route

from apply.browser import Chrome

FIXTURES = Path(__file__).parent / "fixtures"
URLS = {
    "greenhouse": "https://job-boards.greenhouse.io/acme/jobs/123",
    "lever": "https://jobs.lever.co/acme/abc",
    "ashby": "https://jobs.ashbyhq.com/acme/def",
}


class FakeSites:
    def __init__(self) -> None:
        self.submissions: list[str] = []
        self.requests: list[str] = []

    async def handle(self, route: Route) -> None:
        url, method = route.request.url, route.request.method
        self.requests.append(f"{method} {url}")
        if method == "POST":
            self.submissions.append(url)
            await route.fulfill(body="ok")
            return
        if url.endswith("/widgets.js"):
            name, kind = "widgets.js", "text/javascript"
        else:
            site = next(s for s in URLS if s in url)
            name, kind = f"{site}.html", "text/html"
        await route.fulfill(body=(FIXTURES / name).read_text(), content_type=kind)

    async def attach(self, context: BrowserContext) -> None:
        await context.route("**/*", self.handle)


async def chrome(profile: Path, **kwargs: bool) -> tuple[Chrome, FakeSites]:
    browser = Chrome(profile, headless=True, settle=0.05, **kwargs)
    sites = FakeSites()
    await sites.attach(await browser.open())
    return browser, sites
