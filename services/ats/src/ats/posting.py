"""Reads a posting's description from its own page, for openings that arrived without one.

The address comes from a third party list, so only https to public addresses is followed, every
redirect is checked the same way, and the answer is capped.
"""

import asyncio
import html
import ipaddress
import json
import re
import socket
from collections.abc import Awaitable, Callable
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx2 as httpx

MAX_BYTES = 3 * 1024 * 1024
MAX_TEXT = 100_000
REDIRECTS = 4
AGENT = "Internly/1.0"

Resolve = Callable[[str], Awaitable[list[str]]]


class NotFound(Exception):
    """The message is shown to the person."""


async def resolve(host: str) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return [str(entry[4][0]) for entry in found]


async def _allowed(url: str, lookup: Resolve) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.port not in (None, 443):
        raise NotFound("Only https links can be read.")
    try:
        addresses = await lookup(parts.hostname)
        public = all(ipaddress.ip_address(a).is_global for a in addresses)
    except (OSError, ValueError):
        raise NotFound("The posting's site cannot be found.") from None
    if not addresses or not public:
        raise NotFound("That link does not lead to a public site.")


async def _get(client: httpx.AsyncClient, url: str, lookup: Resolve, accept: str) -> bytes:
    for _ in range(REDIRECTS + 1):
        await _allowed(url, lookup)
        headers = {"User-Agent": AGENT, "Accept": accept}
        async with client.stream("GET", url, headers=headers) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get("location", ""))
                continue
            if response.status_code != 200:
                if response.status_code == 429:
                    raise NotFound("The posting's site is busy. Try again in a minute.")
                raise NotFound(f"The posting page answered {response.status_code}.")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise NotFound("The posting page is too large.")
            return bytes(body)
    raise NotFound("The posting page redirects too many times.")


class _Text(HTMLParser):
    """Markup as plain lines that keep its shape: "## " starts a heading, "• " a list item."""

    BLOCKS = {"p", "br", "li", "div", "h1", "h2", "h3", "h4", "h5", "ul", "ol", "tr", "table"}
    BOLD = {"b", "strong", "h1", "h2", "h3", "h4", "h5"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.words: list[str] = []
        self.plain = False  # the line so far has text that is not bold
        self.bold = 0
        self.bullet = False

    def flush(self) -> None:
        line = " ".join("".join(self.words).split())
        if line:
            if self.bullet:
                line = "• " + line.lstrip("•·-* ")
                self.bullet = False
            elif not self.plain and len(line) <= 90:
                line = "## " + line
            self.lines.append(line)
        self.words, self.plain = [], False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.BLOCKS:
            self.flush()
        if tag == "li":
            self.bullet = True
        if tag in self.BOLD:
            self.bold += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self.BLOCKS:
            self.flush()
        if tag in self.BOLD:
            self.bold = max(0, self.bold - 1)

    def handle_data(self, data: str) -> None:
        self.words.append(data)
        if data.strip() and not self.bold:
            self.plain = True


def plain(markup: str) -> str:
    parser = _Text()
    # Some sites escape the markup inside their JSON a second time.
    parser.feed(html.unescape(markup) if "&lt;" in markup else markup)
    parser.close()
    parser.flush()
    return "\n".join(parser.lines)[:MAX_TEXT]


def _job_posting(page: str) -> str:
    """schema.org JobPosting, which Workday, Ashby, Eightfold, Jobvite and many others publish."""
    pattern = r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>"
    for match in re.finditer(pattern, page, re.DOTALL | re.IGNORECASE):
        try:
            data: Any = json.loads(match.group(1).strip(), strict=False)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return plain(str(item.get("description", "")))
    return ""


def _feed(url: str) -> str | None:
    """Some sites have a public address that gives the posting as data, with its formatting."""
    parts = urlsplit(url)
    host, path = parts.hostname or "", parts.path.strip("/").split("/")
    if re.fullmatch(r"(job-)?boards(\.eu)?\.greenhouse\.io", host):
        if len(path) >= 3 and path[1] == "jobs" and path[2].isdigit():
            return f"https://boards-api.greenhouse.io/v1/boards/{path[0]}/jobs/{path[2]}"
    if host.endswith(".myworkdayjobs.com"):
        if re.fullmatch(r"[a-z]{2}-[A-Z]{2}", path[0]):  # a language prefix
            path = path[1:]
        if path and path[-1] == "apply":
            path = path[:-1]
        if len(path) >= 3 and path[1] in ("job", "details"):
            tenant = host.split(".")[0]
            return f"https://{host}/wday/cxs/{tenant}/{path[0]}/job/{'/'.join(path[2:])}"
    if host == "jobs.lever.co" and len(path) >= 2:
        return f"https://api.lever.co/v0/postings/{path[0]}/{path[1]}"
    return None


def _from_feed(data: Any) -> str:  # noqa: ANN401
    if "jobPostingInfo" in data:  # workday
        return plain(str(data["jobPostingInfo"]["jobDescription"]))
    if "content" in data:  # greenhouse
        return plain(html.unescape(str(data["content"])))
    lists = "".join(
        f"<h3>{x.get('text', '')}</h3><ul>{x.get('content', '')}</ul>" for x in data["lists"]
    )
    return plain(f"<div>{data.get('description', '')}</div>{lists}{data.get('additional', '')}")


async def description(url: str, client: httpx.AsyncClient, lookup: Resolve = resolve) -> str:
    feed = _feed(url)
    try:
        if feed:
            # Workday answers 429 to a request that does not ask for JSON.
            text = _from_feed(json.loads(await _get(client, feed, lookup, "application/json")))
        else:
            page = await _get(client, url, lookup, "text/html")
            text = _job_posting(page.decode("utf-8", "replace"))
    except httpx.HTTPError:
        raise NotFound("The posting page could not be reached.") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise NotFound("The posting page could not be understood.") from None
    if len(text) < 100:
        raise NotFound("This site does not publish its description. Paste it instead.")
    return text
