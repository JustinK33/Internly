""" "Fill this page" for sites you sign in to. No real platform is on, so these use a made up one
on a reserved .test address that no real posting can have."""

import asyncio
import json
import sqlite3
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from factory import FIELDS, request
from fake_sites import FakeSites
from fastapi.testclient import TestClient
from test_forms import by_label, run
from test_runner import NAME, Clock, FakeBrowser, tick, view

from apply import engine, sites
from apply.answers import Question, resolve
from apply.app import create_app
from apply.browser import Chrome, Filled, FillError, Look
from apply.models import ApplyRequest, FormField, Upload
from apply.runner import Runner
from apply.store import Store

HOST = "https://careers.example.test"
POSTING = f"{HOST}/jobs/1"
INFO = f"{HOST}/apply/info"
MORE = "https://forms.example.test/apply/more"  # a known host for later steps
SITE = sites.Site(
    "synthetic",
    "",
    None,
    auto=False,
    hosts=r"careers\.example\.test",
    form_hosts=r"forms\.example\.test",
    steps=(
        sites.Step("apply/info", "#info"),
        sites.Step("apply/more", "#more", has_file="#have-resume"),
    ),
)


@pytest.fixture(autouse=True)
def synthetic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sites, "SIGN_IN", (SITE,))
    monkeypatch.setattr(sites, "REVIEW_ONLY", sites.REVIEW_ONLY | {SITE.name})


def field(name: str, label: str, extra: str = "") -> str:
    return f'<label for="{name}">{label}</label><input id="{name}" name="{name}" {extra}>'


FORM = (
    field("first", "First Name *")
    + field("last", "Last Name", 'value="Typed"')
    + field("email", "Email", 'type="email"')
    + field("resume", "Resume", 'type="file"')
    + "<fieldset><legend>Are you legally authorized to work in the United States?</legend>"
    '<label><input type="radio" name="auth" value="Yes" id="yes">Yes</label>'
    '<label><input type="radio" name="auth" value="No" id="no" checked>No</label></fieldset>'
    + field("why", "What is your favourite tool?")
    + '<button type="button">Next</button><button type="submit">Submit</button>'
)


def page(body: str, marker: str = "info", script: str = "") -> str:
    return (
        f'<!doctype html><form id="{marker}" method="post" action="/send">{body}</form>'
        f"<script>{script}</script>"
    )


def serve(fake: FakeSites, info: str = "") -> None:
    fake.extra = {
        POSTING: page(field("first", "First Name"), script="")
        + '<a id="go" href="/apply/info">Apply</a>',
        INFO: info or page(FORM),
        MORE: page('<p id="have-resume">old.pdf</p>' + FORM, "more"),
    }


def applying(**settings: Any) -> ApplyRequest:  # noqa: ANN401
    return request(url=POSTING, fields=FIELDS, **settings)


async def values(browser: Chrome, at: int = -1) -> list[str]:
    tab = browser.tabs["r"]
    target = tab.pages[at]
    return [
        await target.locator(f"#{name}").input_value() for name in ("first", "last", "email", "why")
    ]


async def opened(browser: Chrome, fake: FakeSites, url: str = INFO, info: str = "") -> Any:  # noqa: ANN401
    """The run is started and you have found your way to a page."""
    serve(fake, info)
    await browser.fill("r", applying())
    target = browser.tabs["r"].page
    await target.goto(url)
    return target


def test_only_the_made_up_site_is_a_sign_in_site(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    assert sites.SIGN_IN == ()  # no real platform is on until its form has been seen
    for link in (
        "https://acme.wd1.myworkdayjobs.com/careers/job/x",
        "https://career4.successfactors.com/careers?job=1",
        "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=a",
        "https://acme.fa.oraclecloud.com/hcmUI/CandidateExperience/en/job/1",
        "https://acme.avature.net/careers/JobDetail/1",
        POSTING,
    ):
        assert sites.match(link) is None


def test_a_sign_in_link_opens_the_posting() -> None:
    assert sites.match(POSTING) == (SITE, POSTING)
    assert sites.match("https://careers.example.test.evil.example/jobs/1") is None
    assert sites.match("http://careers.example.test/jobs/1") is None


def test_nothing_is_typed_when_it_opens(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        serve(fake)
        filled = await browser.fill("r", applying())
        assert filled.fields == [] and not filled.captcha
        assert browser.tabs["r"].page.url == POSTING
        assert await browser.tabs["r"].page.locator("#first").input_value() == ""
        assert fake.submissions == []

    run(tmp_path, check)


def test_only_empty_fields_are_filled_and_a_second_press_changes_nothing(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake)
        first = await browser.fill_page("r", applying())
        result = {k: (v.state, v.value, v.source) for k, v in by_label(first).items()}
        assert result["First Name"] == ("filled", "Sam", "profile")
        assert result["Last Name"] == ("filled", "Typed", "site")  # replacePrefill is not for here
        assert result["Resume"] == ("filled", "sam.pdf", "file")
        work = "Are you legally authorized to work in the United States?"
        assert result[work] == ("filled", "No", "site")
        assert await target.locator("#no").is_checked()
        before = await values(browser)
        assert before == ["Sam", "Typed", "sam@example.com", ""]
        # As if the page had read the file and emptied the box.
        await target.locator("#resume").evaluate("e => e.value = ''")
        await target.evaluate(
            "window.changes = 0; document.addEventListener('change', () => window.changes++)"
        )
        second = await browser.fill_page("r", applying())
        assert await values(browser) == before
        assert await target.locator("#resume").evaluate("e => e.files.length") == 0
        assert await target.evaluate("window.changes") == 0
        gone = by_label(second)["Resume"]  # the page shows no file any more
        assert (gone.state, gone.required, gone.value) == ("skipped", True, "")
        assert second.step == first.step
        assert fake.submissions == []

    run(tmp_path, check)


def test_a_reload_neither_attaches_again_nor_claims_the_file(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake)
        await browser.fill_page("r", applying())
        await target.reload()
        resume = by_label(await browser.fill_page("r", applying()))["Resume"]
        assert (resume.state, resume.required, resume.value) == ("skipped", True, "")
        assert await target.locator("#resume").evaluate("e => e.files.length") == 0

    run(tmp_path, check)


def test_a_file_you_already_have_there_is_left(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake, MORE)
        await browser.fill_page("r", applying())
        assert await target.locator("#resume").evaluate("e => e.files.length") == 0
        assert await target.locator("#first").input_value() == "Sam"

    run(tmp_path, check)


REFUSED = {
    "email first sign in": (INFO, page(field("email", "Email", 'type="email"'))),
    "username first": (INFO, page(field("username", "Username"))),
    "registration": (
        INFO,
        page(FORM + field("pw", "Choose a password", 'type="password"')),
    ),
    "show password": (
        INFO,
        page(FORM + field("secret", "Secret", 'type="text" autocomplete="current-password"')),
    ),
    "shown password by label": (INFO, page(FORM + field("s", "Password"))),
    "one time code": (INFO, page(FORM + field("c", "Code", 'autocomplete="one-time-code"'))),
    "job alert": (f"{HOST}/jobs/alerts", page(field("email", "Email"), "alert")),
    "job alert on a step path": (INFO, page(FORM, "alert")),
    "unknown step": (f"{HOST}/apply/review", page(FORM)),
    "login path": (f"{INFO}#/login", page(FORM)),
    "wrong host": ("https://evil.example/apply/info", page(FORM)),
    "another tenant": ("https://other.example.test/apply/info", page(FORM)),
    "not https": ("http://careers.example.test/apply/info", page(FORM)),
}


@pytest.mark.parametrize("case", list(REFUSED))
def test_other_pages_are_refused_and_left_alone(tmp_path: Path, case: str) -> None:
    url, body = REFUSED[case]

    async def check(browser: Chrome, fake: FakeSites) -> None:
        serve(fake)
        await browser.fill("r", applying())
        fake.extra[url] = body
        target = browser.tabs["r"].page
        await target.goto(url)
        boxes = "e => e.map((x) => [x.value, x.checked])"
        before = await target.locator("input").evaluate_all(boxes)
        with pytest.raises(FillError):
            await browser.fill_page("r", applying())
        assert await target.locator("input").evaluate_all(boxes) == before
        assert fake.submissions == []

    run(tmp_path, check)


@pytest.mark.parametrize(
    "turn",
    [
        "history.pushState({}, '', '/login')",
        "document.body.insertAdjacentHTML('beforeend', '<input type=password>')",
    ],
)
def test_the_page_is_checked_while_it_is_filled(tmp_path: Path, turn: str) -> None:
    script = f"document.querySelector('#first').addEventListener('input', () => {{ {turn} }})"

    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake, info=page(FORM, script=script))
        with pytest.raises(FillError, match="changed"):
            await browser.fill_page("r", applying())
        assert await target.locator("#email").input_value() == ""

    run(tmp_path, check)


def test_a_popup_is_held_to_the_same_rules(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        serve(fake)
        await browser.fill("r", applying())
        posting = browser.tabs["r"].page

        async def popup(url: str) -> Any:  # noqa: ANN401
            async with posting.expect_popup() as found:
                await posting.evaluate(f"window.open('{url}')")
            new = await found.value
            await new.wait_for_load_state()
            return new

        fake.extra["https://evil.example/apply/info"] = page(FORM)
        stranger = await popup("https://evil.example/apply/info")
        with pytest.raises(FillError):
            await browser.fill_page("r", applying())
        assert await stranger.locator("#first").input_value() == ""
        form = await popup(INFO)
        await browser.fill_page("r", applying())
        assert await form.locator("#first").input_value() == "Sam"
        assert await stranger.locator("#first").input_value() == ""
        await posting.close()  # the form lives on in its own tab
        assert (await browser.look("r")).state == "open"
        await browser.close("r")
        assert form.is_closed() and stranger.is_closed()

    run(tmp_path, check)


def test_nothing_is_learned_or_called_submitted(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake)
        await browser.fill_page("r", applying())
        await target.locator("#why").fill("Vim")
        look = await browser.look("r")
        assert look.state == "open" and look.learned == []
        await target.evaluate("document.body.innerHTML = '<p>Thank you for applying</p>'")
        assert (await browser.look("r")).state == "open"
        await target.close()
        assert (await browser.look("r")).state == "closed"

    run(tmp_path, check)


def test_another_run_does_not_sign_you_out(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        serve(fake)
        await browser.fill("r", applying())
        context = await browser.open()
        await context.add_cookies([{"name": "session", "value": "1", "url": HOST}])
        await browser.fill("s", request(keepCookies=False))
        assert [c["name"] for c in await context.cookies(HOST)] == ["session"]
        await browser.close("r")
        await browser.fill("t", request(keepCookies=False))
        assert await context.cookies(HOST) == []

    run(tmp_path, check)


def test_a_location_in_your_work_history_is_not_your_home() -> None:
    asked = Question("Location", "text", section="Work Experience 1")
    assert resolve(asked, applying()).value is None
    assert resolve(Question("Location", "text"), applying()).value == FIELDS["location"]
    saved = request(url=POSTING, answers=[("Location", "Springfield")])
    assert resolve(asked, saved).value is None


def test_what_the_press_did_not_fill_is_reported_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A platform may upload at once, and draw radios that have no words of their own."""
    uploads = replace(SITE, upload_url="/upload", uploaded="() => false", buttons=True)
    monkeypatch.setattr(sites, "SIGN_IN", (uploads,))
    body = page(
        field("resume", "Resume", 'type="file"')
        + '<fieldset><legend>Shift</legend><input type="radio" name="s" value="" checked>'
        '<input type="radio" name="s" value=""></fieldset>'
    )

    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake, info=body)
        await target.locator("#resume").set_input_files(
            {"name": "own.pdf", "mimeType": "application/pdf", "buffer": b"%PDF"}
        )
        result = by_label(await browser.fill_page("r", applying()))
        assert (result["Resume"].state, result["Resume"].source) == ("filled", "site")
        assert result["Shift"].state == "filled"
        assert await target.locator("#resume").evaluate("e => e.files[0].name") == "own.pdf"

    run(tmp_path, check)


def test_what_appears_while_filling_is_not_overwritten(tmp_path: Path) -> None:
    script = (
        "document.querySelector('#first').addEventListener('input', () => "
        "{ document.querySelector('#email').value = 'read@example.com' })"
    )

    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake, info=page(FORM, script=script))
        result = by_label(await browser.fill_page("r", applying()))
        assert await target.locator("#email").input_value() == "read@example.com"
        assert result["Email"].source == "site"

    run(tmp_path, check)


def test_two_steps_may_share_one_address(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    one = sites.Step("apply/info", "#info")
    two = sites.Step("apply/info", "#more")
    monkeypatch.setattr(sites, "SIGN_IN", (replace(SITE, steps=(one, two)),))
    resume = field("resume", "Resume", 'type="file"')

    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake, info=page(resume))
        first = await browser.fill_page("r", applying())
        await target.evaluate("document.querySelector('form').id = 'more'")
        await target.locator("#resume").evaluate("e => e.value = ''")
        second = await browser.fill_page("r", applying())
        assert first.step != second.step
        assert by_label(second)["Resume"].source == "file"

    run(tmp_path, check)


@pytest.mark.parametrize(
    "trace",
    [
        "e.target.value = ''",
        "e.target.value = ''; document.body.append('sam.pdf did not upload')",
        "",  # the box keeps the file that never arrived
    ],
)
def test_a_failed_upload_is_not_called_attached_or_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trace: str
) -> None:
    monkeypatch.setattr(engine, "UPLOAD_WAIT", 300)
    uploads = replace(SITE, upload_url="/upload", uploaded="() => true")  # it never sends one
    monkeypatch.setattr(sites, "SIGN_IN", (uploads,))
    script = (
        "window.given = 0; document.querySelector('#resume').addEventListener('change', "
        f"(e) => {{ window.given++; {trace} }})"
    )

    async def check(browser: Chrome, fake: FakeSites) -> None:
        target = await opened(browser, fake, info=page(FORM, script=script))
        for _ in range(2):
            resume = by_label(await browser.fill_page("r", applying()))["Resume"]
            assert (resume.state, resume.required, resume.value) == ("skipped", True, "")
        assert await target.evaluate("window.given") == 1

    run(tmp_path, check)


def test_a_resume_already_there_does_not_hold_back_the_cover_letter(tmp_path: Path) -> None:
    body = page(
        '<p id="have-resume">old.pdf</p>'
        + field("resume", "Resume", 'type="file"')
        + field("cover", "Cover Letter", 'type="file"'),
        "more",
    )
    letter = Upload.model_validate({"filename": "letter.pdf", "data": "JVBERg=="})
    wanted = applying(coverLetter="always").model_copy(update={"coverLetter": letter})

    async def check(browser: Chrome, fake: FakeSites) -> None:
        serve(fake)
        fake.extra[MORE] = body
        await browser.fill("r", wanted)
        target = browser.tabs["r"].page
        await target.goto(MORE)
        await browser.fill_page("r", wanted)
        assert await target.locator("#resume").evaluate("e => e.files.length") == 0
        assert await target.locator("#cover").evaluate("e => e.files.length") == 1

    run(tmp_path, check)


def test_the_tab_you_are_looking_at_is_filled(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        first = await opened(browser, fake)
        async with first.expect_popup() as found:
            await first.evaluate(f"window.open('{INFO}')")
        newer = await found.value
        await newer.wait_for_load_state()
        await newer.evaluate(
            "Object.defineProperty(document, 'visibilityState', { get: () => 'hidden' })"
        )
        await browser.fill_page("r", applying())
        assert await first.locator("#first").input_value() == "Sam"
        assert await newer.locator("#first").input_value() == ""

    run(tmp_path, check)


# The life of a run.


class SignIn(FakeBrowser):
    def __init__(self) -> None:
        super().__init__([])
        self.pages: list[Filled | FillError] = []
        self.presses: list[ApplyRequest] = []
        self.busy: asyncio.Event | None = None

    async def fill_page(self, run_id: str, request: ApplyRequest) -> Filled:
        self.presses.append(request)
        if self.busy:
            await self.busy.wait()
        found = self.pages.pop(0)
        if isinstance(found, FillError):
            raise found
        return found


def begin(tmp_path: Path, **settings: Any) -> tuple[Runner, SignIn, Clock, str]:  # noqa: ANN401
    browser, clock = SignIn(), Clock()
    runner = Runner(Store(tmp_path / "apply.db"), browser, clock)
    run_id = runner.store.add(applying(**settings), SITE.name).id
    asyncio.run(runner.fill_next())
    return runner, browser, clock, run_id


def press(runner: Runner, run_id: str) -> None:
    async def go() -> None:
        shown = runner.fill_page(run_id)
        assert shown and shown.status == "filling"
        await runner.settle(run_id)

    asyncio.run(go())


def test_it_waits_for_you_to_sign_in_and_never_closes(tmp_path: Path) -> None:
    runner, browser, clock, run_id = begin(
        tmp_path, waitMinutes=1, mode="submit", unknownRequired="cancel"
    )
    waiting = view(runner, run_id)
    assert waiting.status == "needs_you" and waiting.canFill and "Sign in" in waiting.message
    assert waiting.submitInSeconds is None and waiting.blockers == []
    clock.now = 100_000
    tick(runner)
    assert view(runner, run_id).status == "needs_you"
    assert browser.closed == [] and browser.submitted == [] and browser.presses == []


def missing(label: str) -> FormField:
    return FormField(label=label, required=True)


def test_each_press_adds_to_the_fields_by_step(tmp_path: Path) -> None:
    runner, browser, _, run_id = begin(tmp_path, unknownRequired="cancel")
    again = NAME.model_copy(update={"source": "site"})
    browser.pages = [
        Filled([NAME, missing("Why")], False, "one"),
        Filled([again, missing("Why")], False, "one"),
        Filled([NAME.model_copy(update={"value": "Other"})], False, "two"),
        FillError("This is not a step Internly knows."),
    ]
    press(runner, run_id)
    assert view(runner, run_id).status == "needs_you" and browser.closed == []
    press(runner, run_id)
    assert view(runner, run_id).fields == [NAME, missing("Why")]
    press(runner, run_id)
    assert [f.value for f in view(runner, run_id).fields] == ["Sam", "", "Other"]
    press(runner, run_id)
    refused = view(runner, run_id)
    assert refused.status == "needs_you" and "not a step" in refused.message
    assert len(refused.fields) == 3 and refused.canFill


def test_the_request_stays_in_memory_until_the_run_ends(tmp_path: Path) -> None:
    runner, browser, _, run_id = begin(tmp_path)
    browser.pages = [Filled([NAME], False, "one")]

    def on_disk() -> Any:  # noqa: ANN401
        with sqlite3.connect(tmp_path / "apply.db") as db:
            return db.execute("SELECT request FROM runs WHERE id = ?", (run_id,)).fetchone()[0]

    assert on_disk() is None
    press(runner, run_id)
    assert on_disk() is None and browser.presses[0].resume
    assert browser.presses[0].resume.data == b"%PDF-1.4"
    for file in tmp_path.glob("apply.db*"):
        assert b"JVBERi0xLjQ" not in file.read_bytes()  # the resume
    done = asyncio.run(runner.applied(run_id))
    assert done and done.status == "submitted" and not done.canFill and done.fields == [NAME]
    assert runner.open == {} and browser.closed == [] and browser.forgotten == [run_id]
    assert runner.fill_page(run_id) is None


def test_a_closed_tab_can_no_longer_be_filled(tmp_path: Path) -> None:
    runner, browser, _, run_id = begin(tmp_path)
    browser.state = Look("closed", [])
    tick(runner)
    waiting = view(runner, run_id)
    assert not waiting.canFill and "Mark applied" in waiting.message
    assert runner.fill_page(run_id) is None


def test_one_fill_at_a_time_and_cancel_stops_it(tmp_path: Path) -> None:
    runner, browser, _, run_id = begin(tmp_path)

    async def go() -> None:
        browser.busy = asyncio.Event()
        browser.pages = [Filled([NAME], False, "one")]
        runner.fill_page(run_id)
        await asyncio.sleep(0)
        second = runner.fill_page(run_id)
        assert second and second.status == "filling"
        await asyncio.sleep(0)
        assert len(browser.presses) == 1
        await runner.tick()
        assert view(runner, run_id).status == "filling"
        await runner.cancel(run_id)
        browser.busy.set()
        await asyncio.sleep(0.01)

    asyncio.run(go())
    assert runner.view(run_id) is None and browser.closed == [run_id]
    assert browser.pages  # it was stopped before it read the page


@pytest.mark.parametrize("fails", [False, True])
def test_a_fill_that_ends_after_the_tab_closed_says_nothing_new(
    tmp_path: Path, fails: bool
) -> None:
    runner, browser, _, run_id = begin(tmp_path)

    async def go() -> None:
        browser.busy = asyncio.Event()
        browser.pages = [FillError("late") if fails else Filled([NAME], False, "one")]
        runner.fill_page(run_id)
        await asyncio.sleep(0)
        browser.state = Look("closed", [])
        await runner.tick()
        assert runner.open[run_id].request is None  # nothing left to fill it with
        browser.busy.set()
        await runner.settle(run_id)

    asyncio.run(go())
    shown = view(runner, run_id)
    assert not shown.canFill and "You closed the tab" in shown.message
    assert shown.status == "needs_you"
    assert shown.fields == ([] if fails else [NAME])


def test_a_tab_closed_before_the_fill_began(tmp_path: Path) -> None:
    runner, browser, _, run_id = begin(tmp_path)

    async def go() -> None:
        browser.pages = [FillError("The tab is closed.")]
        browser.state = Look("closed", [])
        runner.fill_page(run_id)
        runner.open[run_id].request, kept = None, runner.open[run_id].request
        assert kept
        await runner.settle(run_id)

    asyncio.run(go())


def test_the_api_fills_on_each_press(tmp_path: Path) -> None:
    browser = SignIn()
    browser.pages = [Filled([NAME], False, "one")]
    app = create_app(tmp_path / "apply.db", browser, token="t" * 43, watch_every=0.05)

    def wait(client: TestClient, run_id: str, status: str) -> dict[str, Any]:
        for _ in range(100):
            state: dict[str, Any] = client.get(f"/v1/applications/{run_id}").json()
            if state["status"] == status:
                return state
            time.sleep(0.02)
        raise AssertionError(state)

    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + "t" * 43
        body = json.loads(applying().model_dump_json(round_trip=True))
        run_id = client.post("/v1/applications", json=body).json()["id"]
        assert wait(client, run_id, "needs_you")["canFill"]
        assert client.post("/v1/applications/nothing/fill").status_code == 404
        pressed = client.post(f"/v1/applications/{run_id}/fill")
        assert pressed.status_code == 202 and pressed.json()["status"] == "filling"
        assert wait(client, run_id, "ready")["fields"][0]["value"] == "Sam"
        other = client.post(
            "/v1/applications", json=request().model_dump(mode="json", round_trip=True)
        )
        assert client.post(f"/v1/applications/{other.json()['id']}/fill").status_code == 409
