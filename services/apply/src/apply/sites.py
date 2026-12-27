"""What differs between the job sites: where the form is, the submit button, the confirmation."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class Site:
    name: str
    submit: str  # the one button submit() may click
    confirmed_path: str  # where the site lands after a submission
    confirmed_text: str  # or what it says in place of the form


THANKS = (
    r"thank you for (applying|your application|submitting)|application (has been |was )?"
    r"(successfully )?(submitted|received)|we(\W| ha)ve received your application"
)
GREENHOUSE = Site(
    "greenhouse",
    'form button[type=submit]:has-text("Submit")',
    r"/confirmation/?$",
    THANKS,
)
LEVER = Site("lever", "#btn-submit", r"/thanks/?$", THANKS)
ASHBY = Site("ashby", 'button:has-text("Submit Application")', r"/(success|confirmation)$", THANKS)

PART = r"[A-Za-z0-9._\- ]+"


def match(url: str, source: str = "") -> tuple[Site, str] | None:
    """The site of a posting and the address of its form, or None when it is not supported."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        return None
    host, path = parts.hostname, parts.path.strip("/").split("/")
    query = parse_qs(parts.query)
    if re.fullmatch(r"(job-)?boards(\.eu)?\.greenhouse\.io", host):
        if len(path) >= 3 and path[1] == "jobs" and path[2].isdigit():
            return GREENHOUSE, f"https://{host}/{path[0]}/jobs/{path[2]}"
        if path[:2] == ["embed", "job_app"] and "for" in query and "token" in query:
            return GREENHOUSE, url
    if host == "jobs.lever.co" and len(path) >= 2:
        return LEVER, f"https://jobs.lever.co/{path[0]}/{path[1]}/apply"
    if host == "jobs.ashbyhq.com" and len(path) >= 2:
        return ASHBY, f"https://jobs.ashbyhq.com/{path[0]}/{path[1]}/application"
    # A Greenhouse posting shown on the company's own site.
    board = re.fullmatch(f"greenhouse:({PART})", source)
    job = query.get("gh_jid", [""])[0]
    if board and job.isdigit():
        embed = "https://job-boards.greenhouse.io/embed/job_app"
        return GREENHOUSE, f"{embed}?for={board[1]}&token={job}"
    return None


def confirmed(site: Site, url: str, text: str, form_present: bool) -> bool:
    if re.search(site.confirmed_path, urlsplit(url).path):
        return True
    # A thank you above an open form is an introduction, not a confirmation.
    return not form_present and re.search(site.confirmed_text, text, re.IGNORECASE) is not None
