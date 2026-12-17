"""Scan a board list once and write the result as JSON, for comparison with the Swift scanner.

Usage: python -m scraper.parity boards.txt out.json
Reads the network. Run by Scripts/parity.sh.
"""

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from scraper import runner
from scraper.fetch import Http, new_client
from scraper.models import Posting
from scraper.text import canonical


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if value else None


def row(job: Posting) -> dict[str, object]:
    return {
        "canonical": canonical(job.link),
        "company": job.company,
        "title": job.title,
        "link": job.link,
        "posting": job.posting,
        "req": job.req,
        "source": job.source,
        "location": job.location,
        "mode": job.mode,
        "session": job.session,
        "pay": job.pay,
        "details": job.details,
        "employerID": job.employer_id,
        "opened": _iso(job.opened),
    }


async def main(boards: Path, out: Path) -> None:
    lines = boards.read_text().splitlines()
    async with new_client() as client:
        scan = await runner.run(Http(client), lines, datetime.now(UTC))
    out.write_text(
        json.dumps(
            {
                "jobs": [row(job) for job in scan.jobs],
                "failed": sorted(scan.failed),
                "checked": scan.checked,
                "success": len(scan.success),
            },
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        )
    )
    print(f"python: {len(scan.jobs)} jobs, {len(scan.failed)} failed, {scan.checked} checked")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2])))
