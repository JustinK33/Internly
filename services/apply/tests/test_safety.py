"""Things a form asks that must never be answered, signed or remembered."""

from pathlib import Path

from factory import FIELDS, request
from fake_sites import TITLES, TRAPS, FakeSites
from test_forms import by_label, run

from apply.browser import Chrome

PROFILE = FIELDS | {
    "location": "Springfield, IL, USA",
    "website": "https://example.com",
    "github": "https://github.com/sam-example",
    "startDate": "June 2027",
}
SAVED = [
    ("Please sign your full name", "Sam Example"),
    ("Initials", "SE"),
    ("Social Security Number", "000-00-0000"),
    ("Date of birth", "January 1 2000"),
    ("Security answer", "blue"),
    ("If yes, what is the email of that person?", "other@example.com"),
    ("Phone", "+15550199"),
    ("Email", "saved@example.com"),
]
# Left empty: skipped on purpose, or unknown so that you answer it.
SKIPPED = [
    "acc",
    "sign",
    "initials",
    "esign",
    "ack",
    "outer",
    "resumator-eeo_disability_signature-value",
    "who",
    "resumator-eeo_disability_date-value",
]
UNKNOWN = [
    "temp",
    "ref_email",
    "em_phone",
    "sup_phone",
    "ext",
    "device",
    "code",
    "follow",
    "ssn",
    "dob",
    "secret",
    "e_name",
    "e_phone",
    "r_company",
    "r_email",
]
HONEYPOTS = ["hp1", "hp2", "hp3", "hp4", "hp5"]


def test_the_traps_are_left_alone(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        wanted = request(url=TRAPS, fields=PROFILE, answers=SAVED)
        filled = await browser.fill("r", wanted)
        page = browser.tabs["r"].page
        typed = {
            i: await page.locator(f"[id='{i}']").input_value()
            for i in SKIPPED + UNKNOWN + HONEYPOTS
        }
        assert {i: v for i, v in typed.items() if v} == {}
        states: dict[str, list[str]] = {}
        for f in filled.fields:
            states.setdefault(f.label, []).append(f.state)
        for i in SKIPPED:
            label = await page.locator(f"label[for='{i}']").inner_text()
            assert "skipped" in states[label], label
        for i in UNKNOWN:
            label = await page.locator(f"label[for='{i}']").inner_text()
            assert states[label][-1] == "unknown", label  # your own Email comes first
        # A honeypot is not even a question.
        assert len(filled.fields) == len(await page.locator("form > * label[for]").all()) - 5
        result = by_label(filled)
        # Scrolled out of its own box, but a real field.
        assert await page.locator("#first").input_value() == "Sam"
        # A demographic choice in a self identification block still follows your setting.
        assert result["Disability status"].value == "No"
        assert await page.locator("#disability").input_value() == "No, I do not have a disability"
        # A placeholder is not an answer the site filled in.
        assert result["Favourite colour"].state == "unknown"
        assert result["Preferred shift"].state == "unknown"
        assert sites.submissions == []

    run(tmp_path, check)


def test_promises_and_secrets_are_never_learned(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        await browser.fill("r", request(url=TRAPS, fields=PROFILE))
        page = browser.tabs["r"].page
        for i in SKIPPED[1:] + [
            "ssn",
            "dob",
            "secret",
            "e_name",
            "e_phone",
            "r_company",
            "r_email",
            "device",
        ]:
            await page.locator(f"[id='{i}']").fill("typed by hand")
        learned = (await browser.look("r")).learned
        assert [a.question for a in learned] == ["Phone device type"]

    run(tmp_path, check)


def test_a_title_that_sounds_like_a_signature_blocks_nothing(tmp_path: Path) -> None:
    async def check(browser: Chrome, sites: FakeSites) -> None:
        result = by_label(await browser.fill("r", request(url=TITLES, fields=PROFILE)))
        assert {k: v.state for k, v in result.items()} == {
            "Full name": "filled",
            "Email": "filled",
        }

    run(tmp_path, check)
