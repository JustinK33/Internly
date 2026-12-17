from typing import Any

from scraper.parity_diff import compare


def job(url: str = "https://x.test/1", **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    base = {
        "canonical": url,
        "company": "Acme",
        "title": "Software Intern",
        "link": url,
        "posting": url,
        "req": "1",
        "source": "ashby:acme:Acme",
        "location": "NYC",
        "mode": "Hybrid",
        "session": "Summer 2027",
        "pay": "$50/hr",
        "details": "text",
        "employerID": None,
        "opened": None,
    }
    return {**base, **changes}


def side(*jobs: dict[str, Any], failed: list[str] | None = None) -> dict[str, Any]:
    return {"jobs": list(jobs), "failed": failed or []}


def test_identical_runs_have_no_differences() -> None:
    report = compare(side(job(), job("https://x.test/2")), side(job("https://x.test/2"), job()))
    assert report.common == 2
    assert not report.only_swift and not report.only_python and not report.changed
    assert not report.differs


def test_jobs_found_by_only_one_side_are_listed() -> None:
    report = compare(side(job("https://x.test/a")), side(job("https://x.test/b")))
    assert report.only_swift == ["https://x.test/a"]
    assert report.only_python == ["https://x.test/b"]
    assert report.differs


def test_a_changed_field_is_reported_with_both_values() -> None:
    report = compare(side(job(pay="$50/hr")), side(job(pay="$50 - $60/hr")))
    assert report.changed == {"https://x.test/1": {"pay": ("$50/hr", "$50 - $60/hr")}}


def test_failed_boards_are_compared() -> None:
    report = compare(side(failed=["A"]), side(failed=["A", "B"]))
    assert report.failed_only_python == ["B"] and report.failed_only_swift == []
    assert report.differs
