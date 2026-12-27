import asyncio
import json

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from ats import posting
from ats.app import create_app

LONG = "We need Python and SQL. " * 10


async def public(host: str) -> list[str]:
    return ["93.184.216.34"]


def fetch(url: str, pages: dict[str, httpx.Response], lookup: posting.Resolve = public) -> str:
    def handle(request: httpx.Request) -> httpx.Response:
        return pages.get(str(request.url), httpx.Response(404))

    async def run() -> str:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await posting.description(url, client, lookup)

    return asyncio.run(run())


def ld(description: str) -> httpx.Response:
    data = json.dumps({"@type": "JobPosting", "description": description})
    return httpx.Response(200, text=f'<script type="application/ld+json">{data}</script>')


def test_a_job_posting_block_is_read_as_plain_lines() -> None:
    page = ld(f"&lt;p&gt;{LONG}&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Docker&lt;/li&gt;&lt;/ul&gt;")
    text = fetch("https://x.example/job", {"https://x.example/job": page})
    assert text.endswith("\n• Docker") and "<" not in text


def test_greenhouse_and_lever_are_read_from_their_public_data() -> None:
    green = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/12"
    text = fetch(
        "https://job-boards.greenhouse.io/acme/jobs/12",
        {green: httpx.Response(200, json={"content": f"&lt;p&gt;{LONG}&lt;/p&gt;"})},
    )
    assert "Python" in text
    lever = "https://api.lever.co/v0/postings/acme/abc"
    body = {"description": LONG, "lists": [{"text": "Needs", "content": "<li>Rust</li>"}]}
    text = fetch("https://jobs.lever.co/acme/abc/apply", {lever: httpx.Response(200, json=body)})
    assert "Needs" in text and "Rust" in text


@pytest.mark.parametrize(
    "url", ["http://x.example/job", "file:///etc/passwd", "https://x.example:8080/job"]
)
def test_only_https_on_the_usual_port(url: str) -> None:
    with pytest.raises(posting.NotFound):
        fetch(url, {})


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254"])
def test_private_addresses_are_never_fetched(address: str) -> None:
    async def private(host: str) -> list[str]:
        return [address]

    with pytest.raises(posting.NotFound, match="public"):
        fetch("https://x.example/job", {"https://x.example/job": ld(LONG)}, private)


def test_a_redirect_is_checked_like_the_first_address() -> None:
    pages = {
        "https://x.example/a": httpx.Response(302, headers={"location": "https://inside.test/b"}),
        "https://inside.test/b": ld(LONG),
    }

    async def lookup(host: str) -> list[str]:
        return ["127.0.0.1"] if host == "inside.test" else ["93.184.216.34"]

    with pytest.raises(posting.NotFound, match="public"):
        fetch("https://x.example/a", pages, lookup)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<p>hello</p>"),
        httpx.Response(200, text="x" * (posting.MAX_BYTES + 1)),
        httpx.Response(500),
    ],
)
def test_a_page_without_a_usable_description_says_so(response: httpx.Response) -> None:
    with pytest.raises(posting.NotFound):
        fetch("https://x.example/job", {"https://x.example/job": response})


def test_the_route_answers_with_a_reason_instead_of_failing() -> None:
    reply = TestClient(create_app()).post("/v1/description", json={"url": "http://x.example"})
    assert reply.status_code == 200
    assert reply.json() == {"description": "", "reason": "Only https links can be read."}


def test_headings_paragraphs_and_bullets_keep_their_shape() -> None:
    markup = (
        "<p><b><span>Summary</span></b></p><p>As an <b>intern</b> you will build.</p>"
        "<div><p><b>Duties</b></p><ul><li><p>Write code</p></li><li>- Test it</li></ul></div>"
        "<h2>About us</h2><p>We make<br/>things.</p>"
    )
    assert posting.plain(markup).split("\n") == [
        "## Summary",
        "As an intern you will build.",
        "## Duties",
        "• Write code",
        "• Test it",
        "## About us",
        "We make",
        "things.",
    ]


def test_workday_is_read_from_its_feed_which_keeps_the_formatting() -> None:
    feed = "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/careers/job/NY/Intern_1"
    info = {"jobDescription": f"<p><b>Summary</b></p><p>{LONG}</p>"}
    for link in (
        "https://acme.wd1.myworkdayjobs.com/en-US/careers/job/NY/Intern_1",
        "https://acme.wd1.myworkdayjobs.com/careers/job/NY/Intern_1/apply",
    ):
        text = fetch(link, {feed: httpx.Response(200, json={"jobPostingInfo": info})})
        assert text.startswith("## Summary\nWe need")


def test_a_feed_is_asked_for_json() -> None:
    asked = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers["accept"])
        return httpx.Response(200, json={"content": f"<p>{LONG}</p>"})

    async def run() -> str:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            url = "https://boards.greenhouse.io/acme/jobs/1"
            return await posting.description(url, client, public)

    asyncio.run(run())
    assert asked == ["application/json"]
