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


async def _get(client: httpx.AsyncClient, url: str, lookup: Resolve) -> bytes:
    for _ in range(REDIRECTS + 1):
        await _allowed(url, lookup)
        async with client.stream("GET", url, headers={"User-Agent": AGENT}) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get("location", ""))
                continue
            if response.status_code != 200:
                raise NotFound(f"The posting page answered {response.status_code}.")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise NotFound("The posting page is too large.")
            return bytes(body)
    raise NotFound("The posting page redirects too many times.")


class _Text(HTMLParser):
    BLOCKS = {"p", "br", "li", "div", "h1", "h2", "h3", "h4", "ul", "ol", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def plain(markup: str) -> str:
    parser = _Text()
    # Some sites escape the markup inside their JSON a second time.
    parser.feed(html.unescape(markup) if "&lt;" in markup else markup)
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)[:MAX_TEXT]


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
    """Greenhouse and Lever have a public address that gives the posting as data."""
    parts = urlsplit(url)
    host, path = parts.hostname or "", parts.path.strip("/").split("/")
    if re.fullmatch(r"(job-)?boards(\.eu)?\.greenhouse\.io", host):
        if len(path) >= 3 and path[1] == "jobs" and path[2].isdigit():
            return f"https://boards-api.greenhouse.io/v1/boards/{path[0]}/jobs/{path[2]}"
    if host == "jobs.lever.co" and len(path) >= 2:
        return f"https://api.lever.co/v0/postings/{path[0]}/{path[1]}"
    return None


def _from_feed(data: Any) -> str:  # noqa: ANN401
    if "content" in data:  # greenhouse
        return plain(html.unescape(str(data["content"])))
    lists = "".join(f"<p>{x.get('text', '')}</p>{x.get('content', '')}" for x in data["lists"])
    return plain(f"<p>{data.get('description', '')}</p>{lists}{data.get('additional', '')}")


async def description(url: str, client: httpx.AsyncClient, lookup: Resolve = resolve) -> str:
    feed = _feed(url)
    try:
        if feed:
            text = _from_feed(json.loads(await _get(client, feed, lookup)))
        else:
            text = _job_posting((await _get(client, url, lookup)).decode("utf-8", "replace"))
    except httpx.HTTPError:
        raise NotFound("The posting page could not be reached.") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise NotFound("The posting page could not be understood.") from None
    if len(text) < 100:
        raise NotFound("This site does not publish its description. Paste it instead.")
    return text
