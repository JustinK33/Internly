"""What differs between the job sites: where the form is, the submit button, the confirmation."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class Step:
    """One page of a form behind a sign in."""

    path: str  # full match on the path, without its outer slashes
    marker: str  # the element holding this page's questions, found on no other page
    has_file: str = ""  # shows that a file is already attached


@dataclass(frozen=True)
class Site:
    name: str
    submit: str  # the one button submit() may click
    confirmed_path: str | None  # where the site lands after a submission, if that has been seen
    confirmed_text: str | None = None  # or what it says in place of the form
    auto: bool = True  # False: filled for your review only, you press Submit
    ready: str = "input[type=file], input[type=email]"  # the form has arrived
    root: str = ""  # the application form, when the page holds other controls too
    captcha: str = ""  # a widget of its own that waits for you
    refuse: str = ""  # something that shows this form cannot be filled
    uploaded: str = ""  # JavaScript: true once the page shows it has the file of this name
    files_last: bool = False  # attaching opens a notice that only you may answer
    buttons: bool = False  # files are chosen from a menu behind a button
    upload_url: str = ""  # a file is sent here as soon as it is attached, and must arrive
    upload_ok: str = ""  # the key of the reply that says 200 when it did
    dry_attach: bool = True  # False: a blocked upload would clear the form
    next_page: str = ""  # leads to more questions, which are yours
    # Only for sites you sign in to, which have steps. You open each page and press Fill this page.
    hosts: str = ""  # of its postings
    form_hosts: str = ""  # where else its forms live
    steps: tuple[Step, ...] = ()
    # Some employers want an account first. The path of the form you then fill page by page.
    sign_in: str = ""
    code_boxes_are_decoys: bool = False  # questions marked as one time codes to stop browsers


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

IN_TEXT = "name => document.body.innerText.includes(name)"
JAZZHR = Site(
    "jazzhr",
    "#resumator-submit-resume",
    None,
    auto=False,
    ready="#resumator-submit-resume",
    root="#form_submit_new_resume",
    # A checkbox widget. The invisible kind asks for nothing until it has to.
    captcha="div.g-recaptcha:not([data-size=invisible])",
)
JOBVITE = Site(
    "jobvite",
    'form[name="scopeData.applyForm"] button[type=submit]',
    None,
    auto=False,
    ready='form[name="scopeData.applyForm"] input',
    root='form[name="scopeData.applyForm"]',
    uploaded="name => [...document.querySelectorAll('.jv-file-list')]"
    ".some((e) => e.innerText.includes(name))",
    buttons=True,
    upload_url=r"/careers/resource/",
    upload_ok="msgInfo",
    next_page='button[aria-label="Next"]',
)
PAYCOR = Site(
    "paycor",
    'form[name="gnewtonForm"] button.gnewtonSubmitBtn',
    None,
    auto=False,
    ready='form[name="gnewtonForm"] input[type=file]',
    root='form[name="gnewtonForm"]',
    refuse="#questionFrom",
    uploaded="() => Boolean(document.querySelector('[name=ajaxResumeHashFilename]')?.value)",
)
EIGHTFOLD = Site(
    "eightfold",
    '[data-test-id="submitApplicationButton"]',
    r"^/careers/apply/success/?$",
    auto=False,
    ready='[data-test-id="submitApplicationButton"]',
    root='form:has([data-test-id="submitApplicationButton"])',
    uploaded=IN_TEXT,
    files_last=True,
    sign_in="careers/apply",
    code_boxes_are_decoys=True,
)
WORKABLE = Site(
    "workable",
    '[data-ui="apply-button"]',
    None,
    auto=False,
    ready='[data-ui="apply-button"]',
    root='form:has([data-ui="apply-button"])',
    uploaded=IN_TEXT,
    files_last=True,
    upload_url=r"^https://[^/]+\.amazonaws\.com/",
    dry_attach=False,
)
ALL = (GREENHOUSE, LEVER, ASHBY, JAZZHR, JOBVITE, PAYCOR, EIGHTFOLD, WORKABLE)
_WORKDAY_APPLY = r"(.+/)?job/.+/apply(/[A-Za-z]+)?"  # every step has the same address
WORKDAY = Site(
    "workday",
    "",  # nothing is ever submitted
    None,
    auto=False,
    uploaded=IN_TEXT,
    hosts=r"[a-z0-9-]+(\.[a-z0-9-]+)?\.myworkdayjobs\.com",
    steps=tuple(
        Step(
            _WORKDAY_APPLY,
            f"[data-automation-id=applyFlow{page}Page]",
            has_file="[data-automation-id=file-upload-item]" if page == "MyExp" else "",
        )
        for page in (
            "MyInfo",
            "MyExp",
            "PrimaryQuestions",
            "SecondaryQuestions",
            "VoluntaryDisclosures",
        )
    ),
)
# A site is added once its blank form has been seen, see docs/autofill.md.
SIGN_IN: tuple[Site, ...] = (WORKDAY,)
REVIEW_ONLY = {site.name for site in (*ALL, *SIGN_IN) if not site.auto}
TITLES = {"jazzhr": "JazzHR"}  # names that are more than the capitalized word

PART = r"[A-Za-z0-9._\- ]+"


def match(url: str, source: str = "") -> tuple[Site, str] | None:
    """The site of a posting and the address of its form, or None when it is not supported."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        return None
    host, path = parts.hostname, parts.path.strip("/").split("/")
    query = parse_qs(parts.query)
    if found := _without_account(host, "/".join(path), query):
        return found
    for site in SIGN_IN:
        if re.fullmatch(site.hosts, host):
            return site, url  # the posting, you find the way to the form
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


def _without_account(host: str, path: str, query: dict[str, list[str]]) -> tuple[Site, str] | None:
    """The sites filled for review only. Mirrored by AutofillSupport in the app."""

    def on(hosts: str, paths: str) -> re.Match[str] | None:
        return re.fullmatch(paths, path) if re.fullmatch(hosts, host) else None

    def value(name: str, pattern: str) -> str:
        found = query.get(name, [""])[0]
        return found if re.fullmatch(pattern, found) else ""

    if on(r"[a-z0-9-]+\.applytojob\.com", r"apply/[A-Za-z0-9]+(/[^/]+)?"):
        return JAZZHR, f"https://{host}/{path}"
    if job := on(r"jobs\.jobvite\.com", r"([A-Za-z0-9_-]+/job/[A-Za-z0-9]+)(/apply)?"):
        return JOBVITE, f"https://{host}/{job[1]}/apply"
    if on(r"(www\.)?recruitingbypaycor\.com", r"career/(JobIntroduction|SubmitResume)\.action"):
        client, posting = value("clientId", "[A-Za-z0-9]+"), value("id", "[A-Za-z0-9]+")
        if client and posting:
            return (
                PAYCOR,
                f"https://{host}/career/SubmitResume.action?clientId={client}&id={posting}",
            )
    if job := on(r"[a-z0-9-]+\.eightfold\.ai", r"careers/(job/([0-9]+)|apply)"):
        number = job[2] or value("pid", "[0-9]+")
        if number:
            return EIGHTFOLD, f"https://{host}/careers/apply?pid={number}"
    if job := on(r"apply\.workable\.com", r"([A-Za-z0-9_-]+/j/[A-Za-z0-9]+)(/apply)?"):
        return WORKABLE, f"https://{host}/{job[1]}/apply/"
    return None


def confirmed(site: Site, url: str, text: str, form_present: bool) -> bool:
    if site.confirmed_path and re.search(site.confirmed_path, urlsplit(url).path):
        return True
    # A thank you above an open form is an introduction, not a confirmation.
    if form_present or not site.confirmed_text:
        return False
    return re.search(site.confirmed_text, text, re.IGNORECASE) is not None
