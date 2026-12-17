"""Compare the Swift scanner's output with this service's. Run by Scripts/parity.sh.

Usage: python -m scraper.parity_diff swift.json python.json
"""

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FIELDS = (
    "company",
    "title",
    "link",
    "posting",
    "req",
    "source",
    "location",
    "mode",
    "session",
    "pay",
    "details",
    "employerID",
    "opened",
)


@dataclass
class Report:
    common: int = 0
    only_swift: list[str] = field(default_factory=list)
    only_python: list[str] = field(default_factory=list)
    changed: dict[str, dict[str, tuple[Any, Any]]] = field(default_factory=dict)
    failed_only_swift: list[str] = field(default_factory=list)
    failed_only_python: list[str] = field(default_factory=list)

    @property
    def differs(self) -> bool:
        return bool(
            self.only_swift
            or self.only_python
            or self.changed
            or self.failed_only_swift
            or self.failed_only_python
        )


def compare(swift: dict[str, Any], python: dict[str, Any]) -> Report:
    left = {job["canonical"]: job for job in swift["jobs"]}
    right = {job["canonical"]: job for job in python["jobs"]}
    report = Report(common=len(left.keys() & right.keys()))
    report.only_swift = sorted(left.keys() - right.keys())
    report.only_python = sorted(right.keys() - left.keys())
    for url in sorted(left.keys() & right.keys()):
        diffs = {f: (left[url][f], right[url][f]) for f in FIELDS if left[url][f] != right[url][f]}
        if diffs:
            report.changed[url] = diffs
    report.failed_only_swift = sorted(set(swift["failed"]) - set(python["failed"]))
    report.failed_only_python = sorted(set(python["failed"]) - set(swift["failed"]))
    return report


def _short(value: Any, limit: int = 90) -> str:  # noqa: ANN401
    text = repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def main() -> int:
    swift = json.loads(Path(sys.argv[1]).read_text())
    python = json.loads(Path(sys.argv[2]).read_text())
    report = compare(swift, python)
    counts = f"swift {len(swift['jobs'])} jobs, python {len(python['jobs'])} jobs"
    print(f"{counts}, common {report.common}")
    for title, urls in (
        ("only in swift", report.only_swift),
        ("only in python", report.only_python),
    ):
        print(f"\n{title}: {len(urls)}")
        for url in urls:
            print(f"  {url}")
    print(f"\nfields that differ: {len(report.changed)} jobs")
    for url, diffs in report.changed.items():
        print(f"  {url}")
        for name, (a, b) in diffs.items():
            print(f"    {name}: swift={_short(a)} python={_short(b)}")
    print(f"\nfailed only in swift: {report.failed_only_swift}")
    print(f"failed only in python: {report.failed_only_python}")
    return 1 if report.differs else 0


if __name__ == "__main__":
    sys.exit(main())
