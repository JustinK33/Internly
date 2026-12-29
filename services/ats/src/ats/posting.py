"""Reads a posting's description from its own page, for openings that arrived without one.

The address comes from a third party list, so only https to public addresses is followed, every
redirect is checked the same way, and the answer is capped. A site that asks for a person gets one:
nothing here tries to pass a bot check.

Where a site has a better source than its page, the parser is chosen by the address alone, and only
parts of it that match a strict pattern go into another one. No host is ever taken from an answer.
"""

import asyncio
import html
import ipaddress
import json
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit

import httpx2 as httpx

MAX_BYTES = 3 * 1024 * 1024
MAX_TEXT = 100_000
REDIRECTS = 4
AGENT = "Internly/1.0"
ASKS_FOR_A_PERSON = "This site wants a person. Open it in your browser and paste the description."

NAME = r"(?!\.+(?:$|/))[A-Za-z0-9._\-]+"  # one path or query value, never "." or ".."
UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
TOKEN = r"[A-Za-z0-9._~+/=\-]+"
# Workday titles carry punctuation. An encoded dot, slash, backslash or percent sign does not pass.
SEGMENT = r"(?!\.+$)(?:[A-Za-z0-9._~!$&'()*+,;=:@\-]|%(?!2[EeFf5]|5[Cc])[0-9A-Fa-f]{2})+"

Resolve = Callable[[str], Awaitable[list[str]]]


class NotFound(Exception):
    """The message is shown to the person."""


async def resolve(host: str) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return [str(entry[4][0]) for entry in found]


async def _allowed(url: str, lookup: Resolve) -> None:
    parts = urlsplit(url)
    # A user name or a backslash can make two readers of one address see two different hosts.
    plain_host = re.fullmatch(r"[A-Za-z0-9.\-]+(:443)?", parts.netloc)
    if parts.scheme != "https" or not plain_host:
        raise NotFound("Only https links can be read.")
    assert parts.hostname
    try:
        addresses = await lookup(parts.hostname)
        public = all(ipaddress.ip_address(a).is_global for a in addresses)
    except (OSError, ValueError):
        raise NotFound("The posting's site cannot be found.") from None
    if not addresses or not public:
        raise NotFound("That link does not lead to a public site.")


async def _get(
    client: httpx.AsyncClient,
    url: str,
    lookup: Resolve,
    accept: str,
    token: dict[str, str] | None = None,
    follow: bool = True,
) -> bytes:
    """A token is only for the address it was meant for, so with one no redirect is followed."""
    for _ in range(REDIRECTS + 1):
        await _allowed(url, lookup)
        headers = {"User-Agent": AGENT, "Accept": accept, **(token or {})}
        async with client.stream("GET", url, headers=headers, follow_redirects=False) as response:
            challenged = response.headers.get("cf-mitigated") == "challenge"
            if challenged or "x-amzn-waf-action" in response.headers:
                raise NotFound(ASKS_FOR_A_PERSON)
            if response.is_redirect and follow and not token:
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


@dataclass
class _Web:
    client: httpx.AsyncClient
    lookup: Resolve

    async def page(self, url: str) -> str:
        body = await _get(self.client, url, self.lookup, "text/html")
        return body.decode("utf-8", "replace")

    async def data(self, url: str, token: dict[str, str] | None = None, follow: bool = True) -> Any:  # noqa: ANN401
        # Workday answers 429 to a request that does not ask for JSON.
        accept = "application/json"
        return json.loads(await _get(self.client, url, self.lookup, accept, token, follow))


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


VOID = {"br", "hr", "img", "input", "link", "meta"}


class _Part(_Text):
    """The text of the elements that are wanted, without their scripts and apply buttons."""

    def __init__(self, wanted: Callable[[str, dict[str, str]], bool]) -> None:
        super().__init__()
        self.wanted = wanted
        self.inside, self.depth = "", 0  # the wanted element's tag, and how deep in that tag
        self.hidden, self.hidden_depth = "", 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if not self.inside:
            if self.wanted(tag, values):
                self.flush()
                self.inside, self.depth = tag, 1
            return
        self.depth += tag == self.inside
        if self.hidden:
            self.hidden_depth += tag == self.hidden
        elif tag in ("script", "style", "button") or _classes(values) & {"apply", "applylink"}:
            if tag not in VOID:  # one without an end would hide everything after it
                self.hidden, self.hidden_depth = tag, 1
        else:
            super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if not self.inside:
            return
        if not self.hidden:
            super().handle_endtag(tag)
        elif tag == self.hidden:
            self.hidden_depth -= 1
            if not self.hidden_depth:
                self.hidden = ""
        self.depth -= tag == self.inside
        if not self.depth:
            self.flush()
            self.inside = self.hidden = ""

    def handle_data(self, data: str) -> None:
        if self.inside and not self.hidden:
            super().handle_data(data)


def _classes(attrs: dict[str, str]) -> set[str]:
    return set(attrs.get("class", "").split())


def _part(page: str, wanted: Callable[[str, dict[str, str]], bool]) -> str:
    parser = _Part(wanted)
    parser.feed(page)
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


def _under(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def _match(pattern: str, value: str) -> re.Match[str] | None:
    return re.fullmatch(pattern, value)


def _sections(titled: list[tuple[str, str]]) -> str:
    return plain("".join(f"<h3>{title}</h3><div>{text}</div>" for title, text in titled))


# Each source answers None for an address that is not its own.


async def _greenhouse(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    found = _match(rf"/({NAME})/jobs/(\d+)(/.*)?", parts.path)
    if not _match(r"(job-)?boards(\.eu)?\.greenhouse\.io", parts.hostname or "") or not found:
        return None
    board, job = found[1], found[2]
    answer = await web.data(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job}")
    return plain(html.unescape(str(answer["content"])))


async def _lever(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    found = _match(rf"/({NAME})/({NAME})(/apply)?/?", parts.path)
    if parts.hostname != "jobs.lever.co" or not found:
        return None
    answer = await web.data(f"https://api.lever.co/v0/postings/{found[1]}/{found[2]}")
    lists = "".join(
        f"<h3>{x.get('text', '')}</h3><ul>{x.get('content', '')}</ul>" for x in answer["lists"]
    )
    body = f"<div>{answer.get('description', '')}</div>{lists}{answer.get('additional', '')}"
    return plain(body)


async def _workday(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    host, path = parts.hostname or "", parts.path.strip("/").split("/")
    tenant = _match(r"([a-z0-9_\-]+)(\.[a-z0-9\-]+)*\.myworkdayjobs\.com", host)
    if not tenant:
        return None
    if _match(r"[a-z]{2}-[A-Z]{2}", path[0]):  # a language prefix
        path = path[1:]
    if path and path[-1] == "apply":
        path = path[:-1]
    if len(path) < 3 or path[1] not in ("job", "details"):
        return None
    # Accents and brackets are encoded first. A backslash becomes %5C, which does not pass.
    path = [quote(piece, safe="%!$&'()*+,;=:@~") for piece in path]
    if not all(_match(SEGMENT, piece) for piece in path):
        return None
    feed = f"https://{host}/wday/cxs/{tenant[1]}/{path[0]}/job/{'/'.join(path[2:])}"
    answer = await web.data(feed)
    return plain(str(answer["jobPostingInfo"]["jobDescription"]))


async def _adp_workforce(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    cid, job = query.get("cid", [""])[0], query.get("jobId", [""])[0]
    if parts.hostname != "workforcenow.adp.com" or not _match(UUID, cid):
        return None
    if not _match(r"[0-9A-Za-z_\-]+", job):
        return None
    answer = await web.data(
        "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/"
        f"job-requisitions/{job}?{urlencode({'cid': cid})}"
    )
    return plain(str(answer["requisitionDescription"]))


async def _adp_myjobs(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    found = _match(rf"/({NAME})/(?:cx/job-details|job/(\d+))/?", parts.path)
    if parts.hostname != "myjobs.adp.com" or not found:
        return None
    job = found[2] or parse_qs(parts.query).get("reqId", [""])[0]
    if not _match(r"\d+", job):
        return None
    # The token is the anonymous one the career site hands every visitor.
    site = await web.data(
        f"https://myjobs.adp.com/public/staffing/v1/career-site/{found[1]}", follow=False
    )
    token = str(site["myJobsToken"])
    if not _match(TOKEN, token):
        return ""
    answer = await web.data(
        "https://my.adp.com/myadp_prefix/mycareer/public/staffing/v1/job-requisitions/" + job,
        token={"myjobstoken": token},
    )
    found_job = answer["jobRequisitions"][0]
    return plain(
        f"<div>{found_job.get('jobDescription') or ''}</div>"
        f"<div>{found_job.get('jobQualifications') or ''}</div>"
    )


async def _avature(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    if not _under(parts.hostname or "", "avature.net") or "/JobDetail/" not in parts.path:
        return None
    page = await web.page(url)  # some move to the company's own address, checked like any other
    return _part(page, lambda tag, attrs: "article--details" in _classes(attrs))


async def _cornerstone(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    host = parts.hostname or ""
    found = _match(r"/ux/ats/careersite/(\d+)/(?:home/)?requisition/(\d+)(/.*)?", parts.path)
    corp = parse_qs(parts.query).get("c", [""])[0]
    if not _under(host, "csod.com") or not found or not _match(r"[A-Za-z0-9_\-]+", corp):
        return None
    site, job = found[1], found[2]
    page = await web.page(
        f"https://{host}/ux/ats/careersite/{site}/home/requisition/{job}?{urlencode({'c': corp})}"
    )
    token = re.search(r'"token"\s*:\s*"([^"]*)"', page)
    if not token or not _match(TOKEN, token[1]):
        return ""
    # The posting's own host, whatever address the page names for its API.
    answer = await web.data(
        f"https://{host}/services/x/job-requisition/v2/requisitions/{job}/jobDetails?cultureId=1",
        token={"Authorization": f"Bearer {token[1]}"},
    )
    return plain(str(answer["data"]["externalDescription"]))


async def _oracle(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    host = parts.hostname or ""
    found = _match(
        r"/hcmUI/CandidateExperience/[A-Za-z\-]+/sites/([A-Za-z0-9_\-]+)/job/(\d+)/?", parts.path
    )
    if not _under(host, "oraclecloud.com") or not found:
        return None
    query = {
        "expand": "all",
        "onlyData": "true",
        "finder": f'ById;Id="{found[2]}",siteNumber={found[1]}',
    }
    answer = await web.data(
        f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?"
        + urlencode(query, quote_via=quote)
    )
    if not answer["items"]:
        raise NotFound("This posting is no longer on the employer's site.")
    fields = ("Description", "Responsibilities", "Qualifications")
    item = answer["items"][0]
    return plain("".join(f"<div>{item.get(f'External{f}Str') or ''}</div>" for f in fields))


async def _ukg(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if not (_under(host, "ultipro.com") or _under(host, "ukg.net")):
        return None
    if "/OpportunityDetail" not in parts.path:
        return None
    page = await web.page(url)
    start = page.find("CandidateOpportunityDetail({")
    if start < 0:
        return ""
    found, _ = json.JSONDecoder().raw_decode(page, page.index("{", start))
    needs = "".join(
        f"<li>{item['Description']}</li>"
        for key, items in found.items()
        if key.endswith("Criteria")
        for item in items or []
        if item.get("Description")
    )
    return plain(f"<div>{found.get('Description') or ''}</div><ul>{needs}</ul>")


async def _workable(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    found = _match(rf"/({NAME})/j/([A-Za-z0-9]+)(/apply)?/?", parts.path)
    if parts.hostname != "apply.workable.com" or not found:
        return None
    answer = await web.data(
        f"https://apply.workable.com/api/v2/accounts/{found[1]}/jobs/{found[2]}"
    )
    return plain(
        "".join(
            f"<div>{answer.get(k) or ''}</div>" for k in ("description", "requirements", "benefits")
        )
    )


async def _paycor(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    if not _under(parts.hostname or "", "recruitingbypaycor.com"):
        return None
    if parts.path != "/career/JobIntroduction.action":
        return None
    page = await web.page(url)
    return _part(page, lambda tag, attrs: attrs.get("id") == "gnewtonJobDescriptionText")


async def _clearcompany(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    company = _match(r"([a-z0-9\-]+)\.clearcompany\.com", parts.hostname or "")
    job = _match(rf"/careers/jobs/({UUID})(/apply)?/?", parts.path)
    if not company or not job:
        return None
    page = await web.page(f"https://apply.clearcompany.com/{company[1]}?jobId={job[1]}")
    site = re.search(r"""data-site-id=["']([^"']*)["']""", page)
    if not site or not _match(UUID, site[1]):
        return ""
    answer = await web.data(f"https://careers-api.clearcompany.com/v1/{site[1]}/{job[1]}")
    return plain(str(answer["description"]))


async def _taleo(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    if not _under(parts.hostname or "", "taleo.net") or not parts.path.endswith("/jobdetail.ftl"):
        return None
    page = await web.page(url)
    # The page draws itself from one long hidden field.
    field = re.search(r'id="initialHistory"[^>]*?\svalue="([^"]*)"', page)
    if not field:
        return ""
    blocks = [
        unquote(piece[3:]).replace("\\:", ":")
        for piece in html.unescape(field[1]).split("!|!")
        if piece.startswith("!*!")
    ]
    return plain("".join(f"<div>{block}</div>" for block in dict.fromkeys(blocks)))


async def _smartrecruiters(url: str, web: _Web) -> str | None:
    parts = urlsplit(url)
    found = _match(r"/([A-Za-z0-9_\-]+)/(\d+)(-[^/]*)?/?", parts.path)
    if parts.hostname != "jobs.smartrecruiters.com" or not found:
        return None
    answer = await web.data(
        f"https://api.smartrecruiters.com/v1/companies/{found[1]}/postings/{found[2]}"
    )
    sections = answer["jobAd"]["sections"]
    order = ("companyDescription", "jobDescription", "qualifications", "additionalInformation")
    return _sections(
        [
            (sections[k]["title"], sections[k]["text"])
            for k in order
            if sections.get(k, {}).get("text")
        ]
    )


SOURCES = (
    _greenhouse,
    _lever,
    _workday,
    _adp_workforce,
    _adp_myjobs,
    _avature,
    _cornerstone,
    _oracle,
    _ukg,
    _workable,
    _paycor,
    _clearcompany,
    _taleo,
    _smartrecruiters,
)


async def _from_page(url: str, web: _Web) -> str:
    parts = urlsplit(url)
    if parts.hostname == "careers.itw.com" and parts.path.startswith("/global/en/"):
        url = url.replace("/global/en/", "/us/en/", 1)  # the old address forgets the job
    page = await web.page(url)
    # SuccessFactors pages sit on the employer's own host, so only the page can say what it is.
    if "j2w." in page:
        text = _part(page, lambda tag, attrs: tag == "div" and "job" in _classes(attrs))
        if text:
            return text
    return _job_posting(page)


async def description(url: str, client: httpx.AsyncClient, lookup: Resolve = resolve) -> str:
    web = _Web(client, lookup)
    try:
        await _allowed(url, lookup)
        text = None
        for source in SOURCES:
            text = await source(url, web)
            if text is not None:
                break
        if text is None:
            text = await _from_page(url, web)
    except (httpx.HTTPError, httpx.InvalidURL):
        raise NotFound("The posting page could not be reached.") from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        raise NotFound("The posting page could not be understood.") from None
    if len(text) < 100:
        raise NotFound("This site does not publish its description. Paste it instead.")
    # Half of a two part character cannot be sent on.
    return text.encode("utf-8", "replace").decode()
