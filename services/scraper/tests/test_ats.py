import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fakeweb import LIVE_PAGE, FakeWeb

from scraper.ats import BoardResult, endpoint, fetch_board, parse_board

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)

DESCRIPTION = (
    "Join us for Summer 2027.\n"
    "Undergraduate students graduating in May 2028 are encouraged to apply.\n"
    "Pay: $50 - $60 per hour."
)


def scan(web: FakeWeb, line: str, dated: frozenset[str] = frozenset()) -> BoardResult:
    return asyncio.run(fetch_board(web.http(), line, NOW, dated))


def ashby_row(**changes: Any) -> dict[str, Any]:  # noqa: ANN401
    row = {
        "id": "abc-123",
        "title": "Software Engineer Intern",
        "location": "San Francisco, CA",
        "isListed": True,
        "workplaceType": "Hybrid",
        "descriptionPlain": DESCRIPTION,
        "jobUrl": "https://jobs.ashbyhq.com/acme/abc-123",
        "applyUrl": "https://jobs.ashbyhq.com/acme/abc-123/application",
    }
    return {**row, **changes}


def ashby_web(*rows: dict[str, Any]) -> FakeWeb:
    web = FakeWeb()
    web.json(endpoint(parse_board("ashby:acme:Acme")), {"jobs": list(rows)})  # type: ignore[arg-type]
    web.page("https://jobs.ashbyhq.com/acme/abc-123/application")
    return web


ASHBY = "ashby:acme:Acme"


def test_ashby_posting() -> None:
    web = ashby_web(ashby_row(compensation={"compensationTierSummary": "$50 - $60 / hour"}))
    web.page(
        "https://jobs.ashbyhq.com/acme/abc-123",
        b'<script type="application/ld+json">{"@type":"JobPosting",'
        b'"title":"Software Engineer Intern","datePosted":"2026-08-14"}</script>',
    )
    result = scan(web, ASHBY)
    assert result.ok and result.checked == 1 and result.failed is None
    [job] = result.jobs
    assert (job.company, job.title, job.req, job.source) == (
        "Acme",
        "Software Engineer Intern",
        "abc-123",
        ASHBY,
    )
    assert job.link == "https://jobs.ashbyhq.com/acme/abc-123/application"
    assert job.posting == "https://jobs.ashbyhq.com/acme/abc-123"
    assert (job.location, job.mode, job.session) == ("San Francisco, CA", "Hybrid", "Summer 2027")
    assert job.pay == "$50 - $60 / hour"
    assert job.details == DESCRIPTION
    assert job.employer_id is None
    assert job.opened is not None and job.opened.astimezone().date().isoformat() == "2026-08-14"
    assert job.checked == NOW and job.seen == NOW


def test_lever_posting() -> None:
    web = FakeWeb()
    web.json(
        endpoint(parse_board("lever:acme:Acme")),  # type: ignore[arg-type]
        [
            {
                "id": "9f2c",
                "text": "Data Science Intern",
                "categories": {"location": "Remote - US"},
                "country": "US",
                "descriptionPlain": "Summer 2027 data science internship.",
                "lists": [
                    {"content": "<li>Undergraduate students graduating in 2028</li>"},
                    {"content": "<li>Pay: $45 an hour</li>"},
                ],
                "additionalPlain": "Equal opportunity employer.",
                "hostedUrl": "https://jobs.lever.co/acme/9f2c",
                "applyUrl": "https://jobs.lever.co/acme/9f2c/apply",
                "workplaceType": "remote",
            }
        ],
    )
    web.page("https://jobs.lever.co/acme/9f2c/apply")
    web.page("https://jobs.lever.co/acme/9f2c", b"<html>no structured data</html>")
    [job] = scan(web, "lever:acme:Acme").jobs
    assert (job.title, job.req, job.location, job.mode) == (
        "Data Science Intern",
        "9f2c",
        "Remote - US",
        "Remote",
    )
    assert job.session == "Summer 2027" and job.pay == "$45 an hour"
    assert "Undergraduate students" in job.details and job.details.endswith("employer.")
    assert job.opened is None


def greenhouse_web(detail: dict[str, Any] | None, listed: dict[str, Any] | None = None) -> FakeWeb:
    base = endpoint(parse_board("greenhouse:acme:Acme"))  # type: ignore[arg-type]
    row = {
        "id": 111,
        "title": "Software Engineering Intern",
        "location": {"name": "New York, NY"},
        "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/111",
        "internal_job_id": 999,
        "first_published": "2026-08-14T10:30:00-04:00",
        **(listed or {}),
    }
    web = FakeWeb()
    web.json(base, {"jobs": [row]})
    if detail is not None:
        web.json(f"{base}/111?pay_transparency=true", {**row, **detail})
    web.page("https://job-boards.greenhouse.io/acme/jobs/111")
    return web


# Greenhouse sends the description as escaped HTML.
GREENHOUSE_DETAIL = {
    "content": "&lt;p&gt;" + DESCRIPTION.replace("\n", "&lt;br&gt;") + "&lt;/p&gt;"
}


def test_greenhouse_posting() -> None:
    [job] = scan(greenhouse_web(GREENHOUSE_DETAIL), "greenhouse:acme:Acme").jobs
    assert job.link == "https://job-boards.greenhouse.io/acme/jobs/111#app"
    assert job.posting == "https://job-boards.greenhouse.io/acme/jobs/111"
    assert (job.req, job.employer_id, job.mode) == ("111", "greenhouse-999", "Unspecified")
    assert job.session == "Summer 2027" and job.pay == "$50 - $60 per hour"
    assert job.opened == datetime(2026, 8, 14, 14, 30, tzinfo=UTC)


def test_greenhouse_skips_a_job_whose_detail_fails() -> None:
    result = scan(greenhouse_web(None), "greenhouse:acme:Acme")
    assert result.ok and result.jobs == [] and result.incomplete == 0  # a 404 means it is gone


def test_greenhouse_does_not_fetch_detail_outside_the_us() -> None:
    web = greenhouse_web(GREENHOUSE_DETAIL, {"location": {"name": "London, UK"}})
    assert scan(web, "greenhouse:acme:Acme").jobs == []
    assert not any("pay_transparency" in url for url in web.requests)


def test_each_rule_can_reject_a_posting() -> None:
    rejected: dict[str, dict[str, Any]] = {
        "unlisted": {"isListed": False},
        "not an internship": {"title": "Senior Software Engineer"},
        "excluded role": {"title": "Marketing Intern"},
        "outside the us": {"location": "Toronto, Canada"},
        "no session": {"descriptionPlain": DESCRIPTION.replace("Summer 2027", "next year")},
        "not undergraduate": {"descriptionPlain": DESCRIPTION.replace("Undergraduate", "PhD only")},
        "no pay": {"descriptionPlain": DESCRIPTION.replace("$50 - $60 per hour", "pay varies")},
        "unpaid": {"descriptionPlain": DESCRIPTION + "\nThis is an unpaid internship."},
        "no posting url": {"jobUrl": None},
        "no apply url": {"applyUrl": None},
        "apply url is not https": {"applyUrl": "http://jobs.ashbyhq.com/acme/abc-123"},
        "no id": {"id": None},
    }
    for reason, change in rejected.items():
        result = scan(ashby_web(ashby_row(**change)), ASHBY)
        assert result.ok and result.checked == 1, reason
        assert result.jobs == [], reason


def _redirect_to_live(web: FakeWeb, url: str, target: str) -> None:
    """The target answers 200 with a real page, so only the redirect itself can fail the check."""
    web.redirect(url, target)
    web.page(target)


def test_a_posting_that_is_not_live_is_dropped() -> None:
    apply = "https://jobs.ashbyhq.com/acme/abc-123/application"
    cases: dict[str, Callable[[FakeWeb], None]] = {
        "404": lambda web: web.page(apply, status=404),
        "closed text": lambda web: web.page(
            apply, b"<p>This job is no longer accepting applications</p>" + LIVE_PAGE
        ),
        "job not found": lambda web: web.page(apply, b"Job not found" + LIVE_PAGE),
        "too short": lambda web: web.page(apply, b"<html>ok</html>"),
        "redirected elsewhere": lambda web: _redirect_to_live(web, apply, "https://x.test/other"),
        "redirected to http": lambda web: _redirect_to_live(web, apply, "http://x.test/abc-123"),
    }
    for reason, break_it in cases.items():
        web = ashby_web(ashby_row())
        break_it(web)
        result = scan(web, ASHBY)
        assert result.jobs == [] and result.incomplete == 0, reason  # closed, not unknown


def test_a_redirect_that_keeps_the_requisition_is_live() -> None:
    web = ashby_web(ashby_row())
    web.redirect(
        "https://jobs.ashbyhq.com/acme/abc-123/application",
        "https://jobs.ashbyhq.com/acme/abc-123/application?src=x",
    )
    web.page("https://jobs.ashbyhq.com/acme/abc-123/application?src=x")
    assert len(scan(web, ASHBY).jobs) == 1


def test_posting_page_is_not_fetched_for_a_date_already_known() -> None:
    web = ashby_web(ashby_row())
    web.page("https://jobs.ashbyhq.com/acme/abc-123")
    scan(web, ASHBY, dated=frozenset({"https://jobs.ashbyhq.com/acme/abc-123"}))
    assert "https://jobs.ashbyhq.com/acme/abc-123" not in web.requests


def test_posting_page_is_not_fetched_for_other_hosts() -> None:
    row = ashby_row(jobUrl="https://careers.example.com/abc-123")
    web = ashby_web(row)
    scan(web, ASHBY)
    assert "https://careers.example.com/abc-123" not in web.requests


def test_a_failing_board_is_reported_and_does_not_raise() -> None:
    for web in (FakeWeb(), _bad_json(), _not_a_list()):
        result = scan(web, ASHBY)
        assert not result.ok and result.failed == "Acme" and result.jobs == []


def _bad_json() -> FakeWeb:
    web = FakeWeb()
    web.page(endpoint(parse_board(ASHBY)), b"<html>oops</html>")  # type: ignore[arg-type]
    return web


def _not_a_list() -> FakeWeb:
    web = FakeWeb()
    web.json(endpoint(parse_board(ASHBY)), {"jobs": "none"})  # type: ignore[arg-type]
    return web


def test_invalid_board_lines_are_reported_without_a_request() -> None:
    for line in (
        "ashby:acme",
        "ashby:acme:Acme:extra",
        "workday:acme:Acme",
        "ashby:../etc:Acme",
        "ashby:..:Acme",
        "ashby:a b:Acme",
        "",
    ):
        web = FakeWeb()
        result = scan(web, line)
        assert not result.ok and result.failed == line, line
        assert web.requests == [], line


def test_parse_board_lowercases_the_slug_and_keeps_the_line() -> None:
    board = parse_board("greenhouse:SpaceX:SpaceX")
    assert board is not None
    assert (board.platform, board.slug, board.company) == ("greenhouse", "spacex", "SpaceX")
    assert board.line == "greenhouse:SpaceX:SpaceX"


# "Could not check" is not "closed": a posting we could not confirm must not look removed.


def test_a_live_check_that_cannot_be_made_is_incomplete_and_not_a_closed_posting() -> None:
    apply = "https://jobs.ashbyhq.com/acme/abc-123/application"
    cases: dict[str, Callable[[FakeWeb], None]] = {
        "503": lambda web: web.page(apply, status=503),
        "429": lambda web: web.page(apply, status=429),
        "504": lambda web: web.page(apply, status=504),
        "connection down": lambda web: web.down(apply),
    }
    for reason, break_it in cases.items():
        web = ashby_web(ashby_row())
        break_it(web)
        result = scan(web, ASHBY)
        assert result.ok and result.jobs == [] and result.incomplete == 1, reason
        assert result.checked == 1, reason


def test_postings_that_were_confirmed_are_kept_when_another_could_not_be_checked() -> None:
    good, flaky = ashby_row(), ashby_row(id="def-456", title="Data Science Intern")
    flaky["jobUrl"] = "https://jobs.ashbyhq.com/acme/def-456"
    flaky["applyUrl"] = "https://jobs.ashbyhq.com/acme/def-456/application"
    web = ashby_web(good, flaky)
    web.page(flaky["applyUrl"], status=503)
    result = scan(web, ASHBY)
    assert [job.req for job in result.jobs] == ["abc-123"] and result.incomplete == 1


def test_a_greenhouse_detail_that_cannot_be_read_is_incomplete() -> None:
    web = greenhouse_web(GREENHOUSE_DETAIL)
    detail = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/111?pay_transparency=true"
    web.page(detail, status=503)
    result = scan(web, "greenhouse:acme:Acme")
    assert result.ok and result.jobs == [] and result.incomplete == 1
    web.down(detail)
    assert scan(web, "greenhouse:acme:Acme").incomplete == 1


def test_verify_says_live_closed_or_unknown() -> None:
    from scraper.ats import verify
    from scraper.models import Posting

    web = ashby_web(ashby_row())
    job = Posting(
        company="A",
        title="T",
        link="https://jobs.ashbyhq.com/acme/abc-123/application",
        req="abc-123",
        seen=NOW,
    )
    assert asyncio.run(verify(web.http(), job)) == "live"
    web.page(job.link, status=404)
    assert asyncio.run(verify(web.http(), job)) == "closed"
    web.page(job.link, status=503)
    assert asyncio.run(verify(web.http(), job)) == "unknown"
    web.down(job.link)
    assert asyncio.run(verify(web.http(), job)) == "unknown"
    job.link = "http://not-https.example/abc-123"
    assert asyncio.run(verify(web.http(), job)) == "closed"
