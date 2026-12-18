from datetime import UTC, datetime

import pytest

from scraper.terms import Season, Term


def at(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    ("text", "term"),
    [
        ("Summer 2027", Term(2027, Season.SUMMER)),
        ("winter 2027", Term(2027, Season.WINTER)),
        ("SPRING 2028", Term(2028, Season.SPRING)),
        ("Fall 2026", Term(2026, Season.FALL)),
        ("N/A", None),
        ("", None),
        ("Summer 27", None),
        ("Autumn 2027", None),
        ("Summer", None),
        ("Summer 2027 extra", None),
        ("2027 Summer", None),
    ],
)
def test_parse(text: str, term: Term | None) -> None:
    assert Term.parse(text) == term


def test_it_prints_the_way_the_list_writes_it() -> None:
    assert str(Term(2027, Season.SUMMER)) == "Summer 2027"


def test_the_start_months_match_the_rules() -> None:
    assert [(s.label, s.month) for s in Season] == [
        ("Winter", 1),
        ("Spring", 3),
        ("Summer", 6),
        ("Fall", 9),
    ]


def coming(now: datetime) -> list[str]:
    every = [Term(y, s) for y in (2026, 2027, 2028, 2029) for s in Season]
    return [str(t) for t in every if t.upcoming(now)]


def test_every_term_that_has_not_started_counts_however_far_ahead() -> None:
    assert coming(at(2026, 12, 17)) == [
        "Winter 2027",
        "Spring 2027",
        "Summer 2027",
        "Fall 2027",
        "Winter 2028",
        "Spring 2028",
        "Summer 2028",
        "Fall 2028",
        "Winter 2029",
        "Spring 2029",
        "Summer 2029",
        "Fall 2029",
    ]


def test_in_april_the_terms_that_started_drop_out() -> None:
    assert coming(at(2027, 4, 1))[:3] == ["Summer 2027", "Fall 2027", "Winter 2028"]
    assert "Spring 2027" not in coming(at(2027, 4, 1))


def test_a_term_that_starts_today_has_started() -> None:
    assert not Term(2027, Season.SUMMER).upcoming(at(2027, 6, 1))
    assert Term(2027, Season.SUMMER).upcoming(at(2027, 5, 31))
    assert Term(2031, Season.FALL).upcoming(at(2026, 12, 17))  # years away still counts
