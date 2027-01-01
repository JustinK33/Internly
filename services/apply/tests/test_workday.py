""" "Fill this page" on Workday, on pages written from the structure of its blank form."""

from pathlib import Path

import pytest
from factory import FIELDS, request
from fake_sites import FIXTURES, FakeSites
from test_forms import by_label, run

from apply import sites
from apply.browser import Chrome, FillError
from apply.models import ApplyRequest

POSTING = "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Boston/Intern_R1"
FORM = f"{POSTING}/apply/applyManually"


def applying(**fields: str) -> ApplyRequest:
    mine = FIELDS | {"location": "Trenton, NJ, USA"} | fields
    return request(url=POSTING, fields=mine, heardFrom="LinkedIn")


async def open_page(browser: Chrome, fake: FakeSites, name: str) -> None:
    fake.extra = {
        POSTING: "<!doctype html><a href='#'>Apply</a>",
        FORM: (FIXTURES / name).read_text(),
    }
    await browser.fill("r", applying())
    await browser.tabs["r"].page.goto(FORM)  # you sign in and open the form


def test_a_workday_posting_waits_for_you() -> None:
    found = sites.match(POSTING)
    assert found and found[0].name == "workday" and found[1] == POSTING
    assert "workday" in sites.REVIEW_ONLY
    assert sites.match("https://myworkdayjobs.com.evil.example/careers/job/x") is None


def test_my_information(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        await open_page(browser, fake, "workday.html")
        result = by_label(await browser.fill_page("r", applying()))
        got = {label.rstrip("*"): (f.state, f.value) for label, f in result.items()}
        assert got["How Did You Hear About Us?"] == ("filled", "LinkedIn")
        assert got["First Name"] == ("filled", "Sam")
        assert got["State"] == ("filled", "NJ")
        assert got["Country Phone Code"][0] == "skipped"
        page = browser.tabs["r"].page
        assert await page.locator("#state").inner_text() == "New Jersey"
        assert await page.locator("#code").input_value() == ""
        assert await page.evaluate("window.pressed") == []

    run(tmp_path, check)


def test_my_experience(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        await open_page(browser, fake, "workday-experience.html")
        for _ in range(2):  # the file is attached once
            result = by_label(await browser.fill_page("r", applying()))
        assert result["Resume/CV"].state == "filled"
        assert result["From"].state == "skipped" and result["From"].required
        assert result["Field of Study"].state == "skipped"
        page = browser.tabs["r"].page
        assert await page.locator("[data-automation-id=file-upload-item]").count() == 1
        for box in ("#where", "#major", "[aria-label=Month]", "[aria-label=Year]"):
            assert await page.locator(box).input_value() == ""

    run(tmp_path, check)


def test_the_account_page_is_left_alone(tmp_path: Path) -> None:
    async def check(browser: Chrome, fake: FakeSites) -> None:
        await open_page(browser, fake, "workday.html")
        page = browser.tabs["r"].page
        await page.set_content(
            '<div data-automation-id="applyFlowMyInfoPage"><input type="password"></div>'
        )
        with pytest.raises(FillError, match="Sign in yourself"):
            await browser.fill_page("r", applying())

    run(tmp_path, check)
