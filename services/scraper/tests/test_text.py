import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from scraper import dates, text

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime.fromtimestamp(1_797_292_800, UTC)
GOLDEN = json.loads((FIXTURES / "rules_golden.json").read_text())

TEXT_FUNCTIONS: dict[str, Callable[[str], Any]] = {
    "key": text.key,
    "web": text.web,
    "canonical": text.canonical,
}


def text_cases() -> list[Any]:
    return [
        pytest.param(name, case["in"], case["out"], id=f"{name}-{i}")
        for name, cases in GOLDEN.items()
        if name in TEXT_FUNCTIONS
        for i, case in enumerate(cases)
    ]


@pytest.mark.parametrize(("name", "value", "expected"), text_cases())
def test_text_matches_swift(name: str, value: str, expected: Any) -> None:  # noqa: ANN401
    assert TEXT_FUNCTIONS[name](value) == expected, f"{name}({value!r})"


def date_cases() -> list[Any]:
    return [
        pytest.param(case["in"], case["out"], id=f"posting_date-{i}")
        for i, case in enumerate(GOLDEN["posting_date"])
    ]


@pytest.mark.parametrize(("case", "expected"), date_cases())
def test_posting_date_matches_swift(case: dict[str, Any], expected: dict[str, str] | None) -> None:
    found = dates.posting_date(case["page"], case["title"], NOW)
    if expected is None:
        assert found is None
        return
    assert found is not None
    # A date-only value is a calendar day, which has no single instant, so compare the local day.
    assert found.astimezone().date().isoformat() == expected["day"]
    if case["utc"]:
        assert found.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") == expected["instant"]


RULES_SECTIONS = {"category", "term", "salary", "undergraduate", "us", "plain"}  # test_rules.py


def test_every_golden_section_is_tested() -> None:
    assert set(GOLDEN) == RULES_SECTIONS | set(TEXT_FUNCTIONS) | {"posting_date"}


# Cases ported from Tests/InternlyTests/Discovery.swift.

PAGE = (
    '<script type="application/ld+json">{"@type":"JobPosting","title":"Software Intern",'
    '"datePosted":"2026-08-14","dateModified":"2026-12-01"}</script>'
)


def test_posting_date_is_a_calendar_day() -> None:
    posted = dates.posting_date(PAGE, "Software Intern", NOW)
    assert posted is not None
    assert (posted.year, posted.month, posted.day) == (2026, 8, 14)
    assert (posted.hour, posted.minute) == (0, 0)  # local midnight, not UTC midnight


def test_posting_date_needs_the_same_title() -> None:
    assert dates.posting_date(PAGE, "Data Intern", NOW) is None


def test_posting_date_ignores_other_date_fields() -> None:
    assert (
        dates.posting_date(PAGE.replace("datePosted", "updatedAt"), "Software Intern", NOW) is None
    )


def test_canonical_drops_tracking_and_apply_suffix() -> None:
    url = "https://jobs.lever.co/zoox/abc-123/apply?utm_source=x&lever-source=y"
    assert text.canonical(url) == "https://jobs.lever.co/zoox/abc-123"
