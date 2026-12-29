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
# Lever addresses that serve a form of every trap, and one that only sounds like it has them.
TRAPS = "https://jobs.lever.co/traps/abc/apply"
TITLES = "https://jobs.lever.co/titles/abc/apply"
# The sites that need no account, by the address of each form.
NEW = {
    "jazzhr": "https://acme.applytojob.com/apply/abc123/Intern",
    "jobvite": "https://jobs.jobvite.com/acme/job/oAbc/apply",
    "paycor": "https://recruitingbypaycor.com/career/SubmitResume.action?clientId=c1&id=j1",
    "eightfold": "https://acme.eightfold.ai/careers/apply?pid=123",
    "workable": "https://apply.workable.com/acme/j/ABC123/apply/",
}
PAGES = {
    TRAPS: "traps.html",
    TITLES: "titles.html",
    "https://recruitingbypaycor.com/career/SubmitResume.action?clientId=q&id=q": (
        "paycor-questions.html"
    ),
} | {url: f"{site}.html" for site, url in NEW.items()}


class FakeSites:
    def __init__(self) -> None:
        self.submissions: list[str] = []
        self.requests: list[str] = []
        self.upload_fails = False
        self.extra: dict[str, str] = {}  # pages a test serves itself

    async def handle(self, route: Route) -> None:
        url, method = route.request.url, route.request.method
        self.requests.append(f"{method} {url}")
        if method == "POST":
            self.submissions.append(url)
            headers = {"access-control-allow-origin": "*"}
            if "/careers/resource/" in url:  # Jobvite says how it went in the body
                code = 500 if self.upload_fails else 200
                await route.fulfill(json={"msgInfo": code, "resourceInfo": {}})
            elif ".amazonaws.com/" in url:
                await route.fulfill(status=403 if self.upload_fails else 204, headers=headers)
            else:
                await route.fulfill(body="ok")
            return
        if url in self.extra:
            await route.fulfill(body=self.extra[url], content_type="text/html")
            return
        if url.endswith("/gpx-util.js"):
            await route.fulfill(body="", content_type="text/javascript")
            return
        if url.endswith("/widgets.js"):
            name, kind = "widgets.js", "text/javascript"
        elif url in PAGES:
            name, kind = PAGES[url], "text/html"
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
