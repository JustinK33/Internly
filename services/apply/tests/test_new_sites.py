"""The job sites that need no account. Each is filled for your review, never submitted for you."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from factory import FIELDS, request
from fake_sites import FIXTURES, NEW, FakeSites
from test_forms import by_label, run
from test_runner import Clock, FakeBrowser, start, tick, view

from apply import browser as browsing
from apply import engine, sites
from apply.answers import Question, resolve
from apply.browser import Chrome, Filled, Look
from apply.models import ApplyRequest, FormField
from apply.policy import blockers
from apply.runner import Runner
from apply.store import Store

PROFILE = FIELDS | {
    "location": "Springfield, IL, USA",
    "address": "1 Main Street",
    "postalCode": "62701",
}


def application(site: str, **settings: Any) -> ApplyRequest:  # noqa: ANN401
    return request(url=NEW[site], fields=PROFILE, **settings)


def states(filled: Filled) -> dict[str, tuple[str, str]]:
    return {k: (v.state, v.value) for k, v in by_label(filled).items()}


@pytest.mark.parametrize(
    "link,form",
    [
        (
            "https://acme.applytojob.com/apply/Ab1/Data-Intern?source=x",
            "https://acme.applytojob.com/apply/Ab1/Data-Intern",
        ),
        ("https://acme.applytojob.com/apply/Ab1", "https://acme.applytojob.com/apply/Ab1"),
        (
            "https://jobs.jobvite.com/acme/job/oAbc?nl=1&fr=false",
            "https://jobs.jobvite.com/acme/job/oAbc/apply",
        ),
        (
            "https://recruitingbypaycor.com/career/JobIntroduction.action?clientId=c1&id=j1",
            "https://recruitingbypaycor.com/career/SubmitResume.action?clientId=c1&id=j1",
        ),
        (
            "https://Acme.eightfold.ai/careers/job/123",
            "https://acme.eightfold.ai/careers/apply?pid=123",
        ),
        (
            "https://acme.eightfold.ai/careers/apply?pid=123",
            "https://acme.eightfold.ai/careers/apply?pid=123",
        ),
        (
            "https://apply.workable.com/acme/j/ABC123",
            "https://apply.workable.com/acme/j/ABC123/apply/",
        ),
    ],
)
def test_each_link_goes_to_its_form(link: str, form: str) -> None:
    found = sites.match(link)
    assert found and found[1] == form and not found[0].auto


@pytest.mark.parametrize(
    "link",
    [
        "http://acme.applytojob.com/apply/Ab1",
        "https://applytojob.com/apply/Ab1",
        "https://acme.applytojob.com.evil.example/apply/Ab1",
        "https://evilapplytojob.com/apply/Ab1",
        "https://acme.applytojob.com/apply",
        "https://jobs.jobvite.com.evil.example/acme/job/oAbc",
        "https://jobs-jobvite.com/acme/job/oAbc",
        "https://jobs.jobvite.com/acme/jobs",
        "https://recruitingbypaycor.com.evil.example/career/JobIntroduction.action?clientId=c&id=j",
        "https://recruitingbypaycor.com/career/JobIntroduction.action?clientId=c",
        "https://recruitingbypaycor.com/career/JobIntroduction.action?clientId=c%2F..&id=j",
        "https://acme.eightfold.ai.evil.example/careers/job/123",
        "https://eightfold.ai/careers/job/123",
        "https://acme.eightfold.ai/careers/job/abc",
        "https://acme.eightfold.ai/careers/apply",
        "https://apply.workable.com.evil.example/acme/j/ABC123",
        "https://apply.workable.com/acme",
        "https://acme.clearcompany.com/careers/jobs/00000000-0000-0000-0000-000000000000/apply",
    ],
)
def test_lookalike_links_are_not_supported(link: str) -> None:
    assert sites.match(link) is None


def test_jazzhr(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        filled = await browser.fill("r", application("jazzhr"))
        result = states(filled)
        assert result["First Name"] == ("filled", "Sam")
        assert result["Email Address"] == ("filled", "sam@example.com")
        assert result["Address"] == ("filled", "1 Main Street")
        assert result["City"] == ("filled", "Springfield")
        assert result["State/Province"] == ("filled", "IL")
        assert result["Postal"] == ("filled", "62701")
        assert result["Resume"] == ("filled", "sam.pdf")
        work = "Are you legally authorized to work in the US on a full time basis?"
        assert result[work] == ("filled", "Yes")
        assert result["Are you a company alum?"] == ("unknown", "")
        assert result["Gender"] == ("filled", "Male")
        assert result["Veteran status"] == ("filled", "No")
        assert result["Disability status"] == ("filled", "No")
        assert result["Name"] == ("skipped", "") and result["Date"] == ("skipped", "")
        box = next(f for f in filled.fields if "confirm you have read" in f.label)
        assert box.state == "skipped" and box.required
        assert next(f for f in filled.fields if f.label == "City").required
        assert filled.captcha
        page = browser.tabs["r"].page
        assert await page.locator("#v2").is_checked()
        assert fake.submissions == []

    run(tmp_path, check)


def test_jobvite(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        filled = await browser.fill("r", application("jobvite"))
        result = states(filled)
        assert result["Resume"] == ("filled", "sam.pdf")
        assert result["First Name"] == ("filled", "Sam")
        assert result["Email"] == ("filled", "sam@example.com")
        authorized = "Are you legally authorized to work in the United States?"
        assert result[authorized] == ("filled", "Yes")
        assert result["Country"] == ("filled", "United States")
        assert "File" not in result and "Cover Letter" not in result
        later = filled.fields[-1]
        assert (later.label, later.state, later.required) == (
            "Questions on the next page",
            "skipped",
            True,
        )
        page = browser.tabs["r"].page
        assert await page.locator("#jv-field-c-0").is_checked()
        assert await page.locator("#step1").count() == 1  # Next is yours to press
        assert await page.locator(".jv-file-list li").all_inner_texts() == ["sam.pdf"]
        assert fake.submissions == ["https://jobs.jobvite.com/careers/resource/resume"]

    run(tmp_path, check)


def test_a_file_is_not_called_attached_until_the_page_shows_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine, "UPLOAD_WAIT", 500)

    async def check(browser: Chrome, fake: FakeSites) -> None:
        for site in ("jobvite", "paycor"):
            filled = await browser.fill(site, application(site))
            resume = by_label(filled)["Resume"]
            assert (resume.state, resume.required, resume.value) == ("skipped", True, "")
        assert fake.submissions == []  # a dry run lets no upload out

    run(tmp_path, check, dry_run=True)


def test_paycor(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        filled = await browser.fill("r", application("paycor"))
        result = states(filled)
        assert result["Resume"] == ("filled", "sam.pdf")
        assert result["First Name"] == ("filled", "Sam")
        assert result["Email Address"] == ("filled", "sam@example.com")
        assert result["Will you now or in the future require sponsorship?"] == ("filled", "No")
        assert not any("Fax" in k or "Text me" in k for k in result)
        assert next(f for f in filled.fields if f.label == "Last Name").required
        assert [f.label.rstrip(" *") for f in filled.fields].count("Resume") == 1
        page = browser.tabs["r"].page
        assert await page.locator("#fax_number").input_value() == ""
        for box in ("#uploadResumeInput", "#resume"):
            assert await page.locator(box).evaluate("e => e.files.length") == 1
        assert fake.submissions == ["https://recruitingbypaycor.com/career/upload"]

    run(tmp_path, check)


def test_paycor_screening_questions_are_refused(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        url = "https://recruitingbypaycor.com/career/SubmitResume.action?clientId=q&id=q"
        with pytest.raises(browsing.FillError, match="questions"):
            await browser.fill("r", request(url=url, fields=PROFILE))
        assert await browser.tabs["r"].page.locator("input:checked").count() == 0

    run(tmp_path, check)


def test_eightfold(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        filled = await browser.fill("r", application("eightfold"))
        result = states(filled)
        assert result["First Name"] == ("filled", "Sam")
        assert result["Will you require sponsorship for an employment Visa?"] == ("filled", "No")
        work = next(k for k in result if k.startswith("Are you legally authorized"))
        assert result[work] == ("filled", "Yes")
        assert result["Preferred Pronoun"][0] == "skipped"
        assert result["Sex"] == ("filled", "Male")
        assert result["Preferred First Name"][0] == "unknown"
        assert result["Please sign by typing your full legal name"] == ("skipped", "")
        assert result[next(k for k in result if "accommodation" in k)] == ("skipped", "")
        # The resume waits behind a notice only you may agree to.
        assert result["Resume/CV"] == ("skipped", "")
        assert next(f for f in filled.fields if f.label == "Resume/CV").required
        page = browser.tabs["r"].page
        assert await page.evaluate("window.agreed") is False
        assert await page.locator("input[type=file]").evaluate("e => e.files.length") == 1
        assert await page.locator("#a2").is_checked()
        assert (await browser.look("r")).state == "open"
        await page.locator("#confirmUploadResume").click()  # you agree
        await page.get_by_role("button", name="×").click()
        await page.get_by_role("dialog", name="Welcome").evaluate("e => e.remove()")
        await page.locator("[data-test-id=submitApplicationButton]").click()  # you submit
        await page.wait_for_url("**/careers/apply/success")
        assert (await browser.look("r")).state == "confirmed"

    run(tmp_path, check)


def test_workable(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        filled = await browser.fill("r", application("workable"))
        result = states(filled)
        assert result["First name"] == ("filled", "Sam")
        assert result["Email"] == ("filled", "sam@example.com")
        assert result["Resume"] == ("filled", "sam.pdf")
        assert result["Photo"][0] != "filled"
        work = "Are you authorized to work lawfully in the United States?"
        assert result[work] == ("filled", "Yes")
        assert result["Which of these do you know?"] == ("unknown", "")
        page = browser.tabs["r"].page
        assert await page.locator("#r1").is_checked()
        assert await page.locator("input[type=checkbox]:checked").count() == 0
        assert await page.locator("#city").input_value() == ""
        assert await page.evaluate("window.agreed") is False
        assert fake.submissions == ["https://acme-uploads.s3.amazonaws.com/"]

    run(tmp_path, check)


@pytest.mark.parametrize("site", ["jobvite", "workable"])
def test_a_failed_upload_is_left_to_you(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, site: str
) -> None:
    monkeypatch.setattr(engine, "UPLOAD_WAIT", 1500)

    async def check(browser: Chrome, fake: FakeSites) -> None:
        fake.upload_fails = True
        resume = by_label(await browser.fill("r", application(site)))["Resume"]
        assert (resume.state, resume.required, resume.value) == ("skipped", True, "")

    run(tmp_path, check)


def test_a_dry_run_does_not_try_to_upload_to_workable(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        filled = await browser.fill("r", application("workable"))
        result = states(filled)
        assert result["Resume (not attached in a dry run)"] == ("skipped", "")
        assert result["First name"] == ("filled", "Sam")
        page = browser.tabs["r"].page
        assert await page.locator("#firstname").input_value() == "Sam"
        assert fake.submissions == []

    run(tmp_path, check, dry_run=True)


def test_jazzhr_sends_nothing_in_a_dry_run(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        await browser.fill("r", application("jazzhr"))
        page = browser.tabs["r"].page
        await page.locator(sites.JAZZHR.submit).click()
        await page.wait_for_timeout(800)
        assert fake.submissions == []
        # Nor may a new tab send it.
        await browser.fill("s", application("jazzhr"))
        other = browser.tabs["s"].page
        await other.evaluate("document.querySelector('form').target = '_blank'")
        await other.locator(sites.JAZZHR.submit).click()
        await other.wait_for_timeout(800)
        assert fake.submissions == []

    run(tmp_path, check, dry_run=True)


def test_your_submit_is_the_only_one(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        await browser.fill("r", application("jazzhr"))
        page = browser.tabs["r"].page
        assert fake.submissions == []
        await page.locator(sites.JAZZHR.submit).click()
        await page.wait_for_timeout(800)
        assert len(fake.submissions) == 1
        # Where JazzHR lands has not been seen, so nothing is reported as submitted.
        assert (await browser.look("r")).state == "open"

    run(tmp_path, check)


GOOD = {"mode": "submit", "unlockedSites": ["jazzhr"], "submitSites": ["jazzhr"]}
NAME = FormField(label="Name", value="Sam", state="filled", required=True, source="profile")


def test_a_review_only_site_is_never_submitted_for_you() -> None:
    settings = request(**GOOD).settings  # type: ignore[arg-type]
    for site in sites.REVIEW_ONLY:
        assert any("review only" in r for r in blockers(settings, site, [NAME], 90, 0, False))
    assert sites.REVIEW_ONLY == {
        "jazzhr",
        "jobvite",
        "paycor",
        "eightfold",
        "workable",
        "workday",
    }


def review_run(tmp_path: Path, **settings: Any) -> tuple[Runner, FakeBrowser, Clock, str]:  # noqa: ANN401
    return start(tmp_path, FakeBrowser(), site="jazzhr", **settings)


def test_a_review_only_tab_is_never_closed_by_waiting(tmp_path: Path) -> None:
    runner, browser, clock, run_id = review_run(tmp_path, waitMinutes=1, **GOOD)
    assert "Mark applied" in view(runner, run_id).message
    clock.now = 100_000
    tick(runner)
    assert view(runner, run_id).status == "ready"
    assert browser.closed == [] and browser.submitted == []


def test_mark_applied_finishes_the_run_and_leaves_the_tab(tmp_path: Path) -> None:
    runner, browser, _, run_id = review_run(tmp_path, keepBrowserOpen=False)
    browser.state = Look("open", [])
    done = asyncio.run(runner.applied(run_id))
    assert done and done.status == "submitted" and not done.auto
    assert browser.closed == [] and done.fields
    asyncio.run(runner.cancel(run_id))  # the app then forgets the run
    assert browser.closed == [] and runner.view(run_id) is None


def test_mark_applied_means_nothing_where_a_confirmation_can_be_seen(tmp_path: Path) -> None:
    runner, _, _, run_id = start(tmp_path)
    done = asyncio.run(runner.applied(run_id))
    assert done and done.status == "ready"


def test_review_only_reasons_use_the_sites_name() -> None:
    reasons = blockers(request(**GOOD).settings, "jazzhr", [NAME], 90, 0, False)  # type: ignore[arg-type]
    assert "JazzHR is review only: you press Submit." in reasons


def test_closing_a_review_only_tab_keeps_the_run_for_mark_applied(tmp_path: Path) -> None:
    runner, browser, _, run_id = review_run(tmp_path)
    browser.state = Look("closed", [])
    tick(runner)
    waiting = view(runner, run_id)
    assert waiting.status == "needs_you" and "Mark applied" in waiting.message and waiting.fields
    done = asyncio.run(runner.applied(run_id))
    assert done and done.status == "submitted" and done.fields
    assert browser.forgotten == [run_id] and browser.closed == []


def test_mark_applied_while_filling_still_ends_the_run(tmp_path: Path) -> None:
    class Slow(FakeBrowser):
        async def fill(self, run_id: str, request: ApplyRequest) -> Filled:
            during = await runner.applied(run_id)  # you press it while the form is being filled
            assert during and during.status in ("queued", "filling")
            return await super().fill(run_id, request)

    browser = Slow()
    runner = Runner(Store(tmp_path / "apply.db"), browser, Clock())
    run_id = runner.store.add(request(), "jazzhr").id
    asyncio.run(runner.fill_next())
    assert view(runner, run_id).status == "submitted" and browser.closed == []


def test_a_failed_upload_does_not_cancel_the_run(tmp_path: Path) -> None:
    resume = FormField(label="Resume", state="skipped", required=True)
    runner, _, _, run_id = start(
        tmp_path, FakeBrowser([NAME, resume]), site="jazzhr", unknownRequired="cancel"
    )
    assert view(runner, run_id).status == "ready"


def test_eightfold_behind_a_sign_in_is_handed_to_you(tmp_path: Path) -> None:
    """Some employers, on their own address, want an account before showing the form."""
    own = "https://careers.acme.example/careers/apply?pid=123"
    wall = (
        '<!doctype html><div role="dialog"><h1>Sign in</h1>'
        '<label for="e">Email</label><input id="e" type="email"><button>Continue</button></div>'
    )

    async def check(browser: Chrome, fake: FakeSites) -> None:
        fake.extra = {
            NEW["eightfold"]: f"<!doctype html><script>location.replace('{own}')</script>",
            own: wall,
        }
        filled = await browser.fill("r", application("eightfold"))
        assert filled.sign_in and filled.fields == []
        page = browser.tabs["r"].page
        with pytest.raises(browsing.FillError, match="Sign in yourself"):
            await browser.fill_page("r", application("eightfold"))
        assert await page.locator("#e").input_value() == ""
        fake.extra[own] = (FIXTURES / "eightfold.html").read_text()  # you sign in
        await page.reload()
        result = states(await browser.fill_page("r", application("eightfold")))
        assert result["First Name"] == ("filled", "Sam")
        assert result["Sex"] == ("filled", "Male")
        assert fake.submissions == []

    run(tmp_path, check)


@pytest.mark.parametrize(
    "label,expected",
    [
        ("Are you Hispanic/Latino?", "No"),
        ("Please identify your race", "Asian"),
        ("Race/Ethnicity (including Hispanic or Latino)", "Asian"),
    ],
)
def test_hispanic_is_its_own_setting(label: str, expected: str) -> None:
    applying = request(fields={"ethnicity": "Asian", "hispanic": "No"})
    assert resolve(Question(label, "combobox"), applying).value == expected


def test_hispanic_is_never_inferred_from_race() -> None:
    applying = request(fields={"ethnicity": "Asian"})
    assert resolve(Question("Are you Hispanic/Latino?", "combobox"), applying).value is None


@pytest.mark.parametrize(
    "text,asked",
    [
        ("A verification code was sent to you. Enter the 8-character code.", True),
        ("We use a security code library.", False),
    ],
)
def test_a_screen_asking_for_an_emailed_code_is_seen(
    tmp_path: Path, text: str, asked: bool
) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        await browser.fill("r", application("jazzhr"))
        page = browser.tabs["r"].page
        await page.evaluate("t => document.body.insertAdjacentText('beforeend', t)", text)
        assert (await browser.look("r")).code is asked

    run(tmp_path, check)
