"""Real Chrome against copies of the three sites' forms."""

import asyncio
import base64
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from factory import FIELDS, request
from fake_sites import URLS, FakeSites, chrome

from apply.browser import Chrome, Filled
from apply.models import ApplyRequest, FormField
from apply.runner import Runner
from apply.store import Store

FULL = FIELDS | {"location": "Springfield, IL, USA", "hourlyPay": "30"}


def run(
    tmp_path: Path, test: Callable[[Chrome, FakeSites], Awaitable[Any]], **kwargs: bool
) -> None:
    async def go() -> None:
        browser, sites = await chrome(tmp_path / "profile", **kwargs)
        try:
            await test(browser, sites)
        finally:
            await browser.shutdown()

    asyncio.run(go())


def by_label(filled: Filled) -> dict[str, FormField]:
    return {f.label.rstrip("*✱ "): f for f in filled.fields}


async def shown(browser: Chrome, selector: str) -> str:
    return str(await browser.tabs["r"].page.locator(selector).first.input_value())


def application(site: str, **kwargs: Any) -> ApplyRequest:  # noqa: ANN401
    kwargs.setdefault("fields", FULL)
    return request(url=URLS[site], **kwargs)


def test_greenhouse(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        result = by_label(await browser.fill("r", application("greenhouse")))
        assert {k: (v.state, v.value) for k, v in result.items()} == {
            "Resume/CV": ("filled", "sam.pdf"),
            "Cover Letter": ("skipped", ""),
            "First Name": ("filled", "Sam"),
            "Last Name": ("filled", "Example"),
            "Email": ("filled", "sam@example.com"),
            "Country": ("filled", "United States"),
            "Phone": ("filled", "+15550100"),
            "LinkedIn Profile": ("filled", "https://linkedin.com/in/sam-example"),
            "Are you legally authorized to work in the United States?": ("filled", "Yes"),
            "Will you now or in the future require sponsorship?": ("filled", "No"),
            "Why do you want to work here?": ("unknown", ""),
            "Gender": ("filled", "Male"),
        }
        page = browser.tabs["r"].page
        values = await page.locator(".select__single-value").all_inner_texts()
        assert values == ["United States +1", "Yes", "No", "Male"]
        assert await shown(browser, "#email") == "sam@example.com"
        assert await page.locator("#resume").evaluate("e => e.files[0].name") == "sam.pdf"
        assert sites.submissions == []

    run(tmp_path, check)


def test_lever(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        result = by_label(await browser.fill("r", application("lever")))
        states = {k: (v.state, v.value) for k, v in result.items()}
        assert states["Full name"] == ("filled", "Sam Example")
        assert states["Current company"] == ("filled", "Initech")
        assert states["University"] == ("filled", "State University")
        assert states["Gender"] == ("filled", "Male")
        assert states["Veteran status"] == ("filled", "No")
        assert states["Pronouns"][0] == "skipped"
        assert states["How did you hear about us?"][0] == "unknown"
        assert states["List any countries of which you are a citizen."][0] == "unknown"
        consent = next(v for k, v in result.items() if "consent" in k)
        assert consent.state == "skipped" and consent.required
        page = browser.tabs["r"].page
        assert await page.locator("input:checked").count() == 0
        assert await page.locator("[name='eeo[veteran]']").input_value() == "I am not a veteran"
        assert sites.submissions == []

    run(tmp_path, check)


def test_ashby(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        result = by_label(await browser.fill("r", application("ashby")))
        assert {k: v.state for k, v in result.items()} == {
            "Resume": "filled",
            "Full Name": "filled",
            "Email": "filled",
            "Current Location": "filled",
            "Are you authorized to work in the United States?": "filled",
            "Race": "filled",
        }
        page = browser.tabs["r"].page
        assert await page.locator("[aria-pressed=true]").inner_text() == "Yes"
        assert await page.locator("#r1").is_checked()
        chosen = await page.locator(".select__single-value").inner_text()
        assert chosen == "Springfield, Illinois, United States"
        # The "fill from resume" box at the top is left alone.
        assert await page.locator("input[type=file]").first.evaluate("e => e.files.length") == 0
        assert sites.submissions == []

    run(tmp_path, check)


@pytest.mark.parametrize("site", list(URLS))
def test_nothing_is_guessed_for_an_empty_profile(tmp_path: Path, site: str) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        empty = application(site, fields={})
        empty.resume = None
        empty.profile.education = []
        empty.profile.experience = []
        result = await browser.fill("r", empty)
        assert [f.label for f in result.fields if f.state == "filled"] == []
        assert sites.submissions == []

    run(tmp_path, check)


def test_the_cover_letter_follows_the_setting(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        letter = {"filename": "cover.pdf", "data": base64.b64encode(b"%PDF").decode()}
        wanted = application("greenhouse", coverLetter="always")
        wanted.coverLetter = type(wanted.resume).model_validate(letter)  # type: ignore[union-attr]
        result = by_label(await browser.fill("r", wanted))
        assert result["Cover Letter"].value == "cover.pdf"

    run(tmp_path, check)


def test_what_you_type_is_learned_and_your_submit_is_seen(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        await browser.fill("r", application("greenhouse"))
        page = browser.tabs["r"].page
        assert (await browser.look("r")).state == "open"
        await page.locator("#question_4").fill("Because of the rockets.")
        learned = (await browser.look("r")).learned
        assert [(a.question, a.answer) for a in learned] == [
            ("Why do you want to work here?*", "Because of the rockets.")
        ]
        await page.locator("button[type=submit]").click()  # you press Submit
        await page.wait_for_selector("form", state="detached")
        assert (await browser.look("r")).state == "confirmed"
        assert len(sites.submissions) == 1
        await page.close()
        assert (await browser.look("r")).state == "closed"

    run(tmp_path, check)


@pytest.mark.parametrize("site", list(URLS))
def test_submit_clicks_the_submit_button_once(tmp_path: Path, site: str) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        await browser.fill("r", application(site))
        await browser.submit("r")
        await browser.tabs["r"].page.wait_for_selector("form", state="detached")
        assert len(sites.submissions) == 1
        assert (await browser.look("r")).state == "confirmed"

    run(tmp_path, check)


def test_a_dry_run_sends_nothing(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        await browser.fill("r", application("greenhouse"))
        page = browser.tabs["r"].page
        await page.locator("button[type=submit]").click()
        await page.wait_for_timeout(300)
        assert sites.submissions == []
        with pytest.raises(Exception, match="dry run"):
            await browser.submit("r")

    run(tmp_path, check, dry_run=True)


@pytest.mark.parametrize(
    "mode,score,sent", [("submit", 90, 1), ("submit", 10, 0), ("review", 90, 0)]
)
def test_the_whole_run_submits_only_when_it_may(
    tmp_path: Path, mode: str, score: int, sent: int
) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        store = Store(tmp_path / "apply.db")
        runner = Runner(store, browser)
        # The made up Ashby form has nothing that needs a person.
        wanted = application(
            "ashby",
            mode=mode,
            unlockedSites=["ashby"],
            submitSites=["ashby"],
            countdown=0,
            score=score,
        )
        run_id = store.add(wanted, "ashby").id
        await runner.fill_next()
        for _ in range(20):
            await runner.tick()
            await asyncio.sleep(0.05)
        assert len(sites.submissions) == sent
        done = runner.view(run_id)
        assert done and done.status == ("submitted" if sent else "ready"), done
        assert done.auto == bool(sent)

    run(tmp_path, check)
