"""The life of a run, with a browser that only records what it is told."""

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import pytest
from factory import request
from fastapi.testclient import TestClient

from apply import schema
from apply.app import create_app
from apply.browser import Filled, FillError, Look
from apply.models import Answer, Application, ApplyRequest, FormField
from apply.runner import Runner
from apply.store import Store

CONTRACT = Path(__file__).parents[1] / "contract"
GOOD: dict[str, Any] = {
    "mode": "submit",
    "unlockedSites": ["lever"],
    "submitSites": ["lever"],
    "countdown": 10,
}
NAME = FormField(label="Name", value="Sam", state="filled", required=True, source="profile")


class FakeBrowser:
    def __init__(self, fields: list[FormField] | None = None, captcha: bool = False) -> None:
        self.fields = [NAME] if fields is None else fields
        self.captcha = captcha
        self.state = Look("open", [])
        self.submitted: list[str] = []
        self.closed: list[str] = []
        self.forgotten: list[str] = []
        self.error: str | None = None

    async def fill(self, run_id: str, request: ApplyRequest) -> Filled:
        if self.error:
            raise FillError(self.error)
        return Filled(self.fields, self.captcha)

    async def fill_page(self, run_id: str, request: ApplyRequest) -> Filled:
        raise FillError("Not a form you step through.")

    async def look(self, run_id: str) -> Look:
        return self.state

    async def submit(self, run_id: str) -> None:
        self.submitted.append(run_id)

    async def close(self, run_id: str) -> None:
        self.closed.append(run_id)

    def forget(self, run_id: str) -> None:
        self.forgotten.append(run_id)

    async def shutdown(self) -> None:
        pass


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def start(
    tmp_path: Path,
    browser: FakeBrowser | None = None,
    site: str = "lever",
    **settings: Any,  # noqa: ANN401
) -> tuple[Runner, FakeBrowser, Clock, str]:
    browser, clock = browser or FakeBrowser(), Clock()
    store = Store(tmp_path / "apply.db")
    runner = Runner(store, browser, clock)
    run_id = store.add(request(**settings), site).id
    asyncio.run(runner.fill_next())
    return runner, browser, clock, run_id


def view(runner: Runner, run_id: str) -> Application:
    app = runner.view(run_id)
    assert app
    return app


def tick(runner: Runner) -> None:
    asyncio.run(runner.tick())


def test_review_mode_never_submits(tmp_path: Path) -> None:
    runner, browser, clock, run_id = start(tmp_path)
    assert view(runner, run_id).status == "ready"
    clock.now = 600
    tick(runner)
    assert browser.submitted == []


def test_submit_mode_counts_down_then_submits_exactly_once(tmp_path: Path) -> None:
    runner, browser, clock, run_id = start(tmp_path, **GOOD)
    assert view(runner, run_id).status == "countdown"
    assert view(runner, run_id).submitInSeconds == 10
    clock.now = 9
    tick(runner)
    assert browser.submitted == []
    for clock.now in (10, 11, 12):
        tick(runner)
    assert browser.submitted == [run_id]
    browser.state = Look("confirmed", [])
    tick(runner)
    done = view(runner, run_id)
    assert done.status == "submitted" and done.auto
    assert browser.closed == []  # the tab stays open unless you chose otherwise


def test_no_confirmation_asks_you_and_never_clicks_again(tmp_path: Path) -> None:
    runner, browser, clock, run_id = start(tmp_path, **GOOD)
    for clock.now in (10, 80, 200, 5000):
        tick(runner)
    assert browser.submitted == [run_id]
    assert view(runner, run_id).status == "needs_you"


@pytest.mark.parametrize(
    "change,fields,captcha,needle",
    [
        ({"unlockedSites": []}, None, False, "locked"),
        ({"submitSites": []}, None, False, "off for"),
        ({"dailyLimit": 0}, None, False, "limit"),
        ({}, [NAME, FormField(label="Why", state="unknown", required=True)], False, "Why"),
        ({}, [NAME, FormField(label="I agree", state="skipped", required=True)], False, "I agree"),
        ({}, None, True, "CAPTCHA"),
        ({}, [NAME.model_copy(update={"source": "salary"})], False, "salary"),
        ({}, [NAME.model_copy(update={"source": "site"})], False, "site filled"),
    ],
)
def test_each_condition_blocks_submission(
    tmp_path: Path,
    change: dict[str, Any],
    fields: list[FormField] | None,
    captcha: bool,
    needle: str,
) -> None:
    browser = FakeBrowser(fields, captcha)
    runner, _, clock, run_id = start(tmp_path, browser, **{**GOOD, **change})
    app = view(runner, run_id)
    assert app.status in ("ready", "needs_you")
    assert any(needle in reason for reason in app.blockers), app.blockers
    clock.now = 100
    tick(runner)
    assert browser.submitted == []


def test_a_captcha_that_appears_during_the_countdown_stops_it(tmp_path: Path) -> None:
    runner, browser, clock, run_id = start(tmp_path, **GOOD)
    browser.state = Look("open", [], captcha=True)
    clock.now = 10
    tick(runner)
    assert browser.submitted == [] and view(runner, run_id).status == "needs_you"


def test_you_can_stop_the_countdown(tmp_path: Path) -> None:
    runner, browser, clock, run_id = start(tmp_path, **GOOD)
    held = runner.hold(run_id)
    assert held and held.status == "ready" and held.submitInSeconds is None
    clock.now = 100
    tick(runner)
    assert browser.submitted == []


def test_the_daily_limit_counts_earlier_submissions(tmp_path: Path) -> None:
    runner, browser, clock, first = start(tmp_path, **{**GOOD, "dailyLimit": 1})
    second = runner.store.add(request(**{**GOOD, "dailyLimit": 1}), "lever").id
    asyncio.run(runner.fill_next())
    clock.now = 10
    tick(runner)
    assert browser.submitted == [first]
    assert any("limit" in r for r in view(runner, second).blockers)


def test_your_own_submit_is_noticed_and_what_you_typed_is_kept(tmp_path: Path) -> None:
    runner, browser, _, run_id = start(tmp_path)
    browser.state = Look("open", [Answer(question="Why?", answer="Because")])
    tick(runner)
    browser.state = Look("confirmed", [])
    tick(runner)
    done = view(runner, run_id)
    assert done.status == "submitted" and not done.auto
    assert done.learned[0].answer == "Because"


def test_waiting_too_long_closes_without_submitting(tmp_path: Path) -> None:
    runner, browser, clock, run_id = start(tmp_path, waitMinutes=1)
    clock.now = 61
    tick(runner)
    app = view(runner, run_id)
    assert app.status == "cancelled" and "Timed out" in app.message
    assert browser.closed == [run_id] and browser.submitted == []
    assert app.fields == []  # nothing personal is kept


def test_closing_the_tab_and_failing_to_fill(tmp_path: Path) -> None:
    runner, browser, _, run_id = start(tmp_path)
    browser.state = Look("closed", [])
    tick(runner)
    assert view(runner, run_id).status == "cancelled"

    broken = FakeBrowser()
    broken.error = "Google Chrome is needed for auto fill."
    runner, _, _, run_id = start(tmp_path, broken)
    app = view(runner, run_id)
    assert app.status == "failed" and "Chrome" in app.message


def test_unknown_questions_follow_the_settings(tmp_path: Path) -> None:
    missing = [FormField(label="Why", state="unknown", required=True)]
    runner, browser, _, run_id = start(tmp_path, FakeBrowser(missing), unknownRequired="cancel")
    assert view(runner, run_id).status == "cancelled" and browser.closed == [run_id]
    optional = [NAME, FormField(label="Nickname", state="unknown")]
    runner, _, _, run_id = start(tmp_path, FakeBrowser(optional), unknownOptional="ask")
    assert view(runner, run_id).status == "needs_you"


def test_paused_fills_nothing(tmp_path: Path) -> None:
    runner, _, _, run_id = start(tmp_path, paused=True)
    assert view(runner, run_id).status == "failed"


def body(**change: Any) -> dict[str, Any]:  # noqa: ANN401
    return request(**change).model_dump(mode="json", round_trip=True)


def test_the_api_queues_reports_and_forgets(tmp_path: Path) -> None:
    browser = FakeBrowser()
    app = create_app(tmp_path / "apply.db", browser, token="t" * 43, watch_every=0.05)
    with TestClient(app) as client:
        assert client.get("/v1/health").status_code == 401
        client.headers["Authorization"] = "Bearer " + "t" * 43
        refused = client.post("/v1/applications", json=body(url="https://x.example/job"))
        assert refused.status_code == 422
        queued = client.post("/v1/applications", json=body())
        assert queued.status_code == 202
        run_id = queued.json()["id"]
        for _ in range(100):
            state = client.get(f"/v1/applications/{run_id}").json()
            if state["status"] == "ready":
                break
            time.sleep(0.02)
        assert state["status"] == "ready" and state["site"] == "lever"
        assert client.delete(f"/v1/applications/{run_id}").status_code == 204
        assert client.get(f"/v1/applications/{run_id}").status_code == 404
        assert browser.closed == [run_id]


def test_the_committed_contract_matches_the_models() -> None:
    for name, text in schema.schemas().items():
        assert (CONTRACT / name).read_text(encoding="utf-8") == text, "run python -m apply.schema"
    Application.model_validate(json.loads((CONTRACT / "application.sample.json").read_text()))


def test_an_emailed_code_asks_for_you_and_keeps_the_tab(tmp_path: Path) -> None:
    browser = FakeBrowser()
    runner, browser, clock, run_id = start(tmp_path, browser, waitMinutes=1)
    browser.state = Look("open", [], code=True)
    tick(runner)
    clock.now = 100_000
    tick(runner)
    run = view(runner, run_id)
    assert run.status == "needs_you" and "emailed you a code" in run.message
    assert browser.closed == []
