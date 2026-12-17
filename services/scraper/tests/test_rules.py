import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from scraper import rules

FIXTURES = Path(__file__).parent / "fixtures"
# Same instant the Swift tests use as "now".
NOW = datetime.fromtimestamp(1_797_292_800, UTC)

GOLDEN = json.loads((FIXTURES / "rules_golden.json").read_text())

FUNCTIONS: dict[str, Callable[[str], Any]] = {
    "category": rules.category,
    "term": lambda s: rules.term(s, NOW),
    "salary": rules.salary,
    "undergraduate": rules.undergraduate,
    "us": rules.us,
    "plain": rules.plain,
}


def golden_cases() -> list[Any]:
    return [
        pytest.param(name, case["in"], case["out"], id=f"{name}-{i}")
        for name, cases in GOLDEN.items()
        if name in FUNCTIONS  # the other sections are checked in test_text.py
        for i, case in enumerate(cases)
    ]


@pytest.mark.parametrize(("name", "text", "expected"), golden_cases())
def test_matches_swift(name: str, text: str, expected: Any) -> None:  # noqa: ANN401
    """Every output was recorded from the Swift Rules by Scripts/rules-golden.sh."""
    assert FUNCTIONS[name](text) == expected, f"{name}({text!r})"


def test_golden_has_every_rules_function() -> None:
    assert set(FUNCTIONS) <= set(GOLDEN)


# The cases below are ported from Tests/InternlyTests/Discovery.swift, one for one.


def test_category() -> None:
    assert rules.category("Airframe Engineering Intern") is None
    assert rules.category("AI Engineering Intern") is not None
    assert rules.category("AI Product Manager MBA Intern") is None
    assert rules.category("Software Engineering Intern, Android") is None


def test_term() -> None:
    assert (
        rules.term("Software Intern - 2027 Summer Term\nGraduating Winter 2028", NOW)
        == "Summer 2027"
    )
    assert rules.term("Software Intern\nGraduating Spring 2028", NOW) is None


def test_salary() -> None:
    assert rules.salary("USA hourly base pay: $60.58") == "$60.58/hr"
    assert rules.salary(rules.plain("Hourly Pay Range\n$55 &mdash; $65 USD")) == "$55 – $65/hr"
    assert rules.salary("Salary range: $8,000 - $10,000 USD per month") is not None
    assert rules.salary("Monthly Salary of $16,500 plus bonus") == "$16,500/month"
    assert rules.salary("$14-$17/hr") is not None
    assert rules.salary("Hourly rate $12 - $16 USD") is None
    assert rules.salary("This is an unpaid internship") is None
    assert rules.salary("Paid internship") is not None


def test_undergraduate() -> None:
    assert rules.undergraduate("Bachelor’s degree, graduating December 2027 or later")
    assert not rules.undergraduate("PhD only")
