#!/usr/bin/env python3
"""Reads each link with the description reader and counts what worked, by platform.

Usage: build/venvs/ats/bin/python Scripts/probe-descriptions.py links.txt [--paycor]

One link on each line. It makes plain GETs, one opening at a time. Paycor asks automated tools
to stay out, so its links are left alone unless you pass --paycor.
"""

import argparse
import asyncio
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import httpx2 as httpx

from ats import posting

PLATFORMS = {
    "adp.com": "ADP",
    "applytojob.com": "JazzHR",
    "ashbyhq.com": "Ashby",
    "avature.net": "Avature",
    "clearcompany.com": "ClearCompany",
    "csod.com": "Cornerstone",
    "eightfold.ai": "Eightfold",
    "greenhouse.io": "Greenhouse",
    "ibm.com": "IBM",
    "jobvite.com": "Jobvite",
    "lever.co": "Lever",
    "myworkdayjobs.com": "Workday",
    "oraclecloud.com": "Oracle",
    "recruitingbypaycor.com": "Paycor",
    "smartrecruiters.com": "SmartRecruiters",
    "taleo.net": "Taleo",
    "tesla.com": "Tesla",
    "ukg.net": "UKG",
    "ultipro.com": "UKG",
    "workable.com": "Workable",
}


def platform(url: str) -> str:
    host = urlsplit(url).hostname or ""
    for domain, name in PLATFORMS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return "SuccessFactors" if "ats=successfactors" in url else host


async def probe(links: list[str], paycor: bool) -> None:
    read, total = Counter(), Counter()
    reasons: list[str] = []
    async with httpx.AsyncClient(timeout=20) as client:
        for url in links:
            name = platform(url)
            if name == "Paycor" and not paycor:
                continue
            total[name] += 1
            try:
                await posting.description(url, client)
                read[name] += 1
            except posting.NotFound as error:
                reasons.append(f"{name}: {error}  {url}")
            await asyncio.sleep(1)
    for name in sorted(total):
        print(f"{name:20} {read[name]:3} of {total[name]}")
    print(f"{'Total':20} {read.total():3} of {total.total()}")
    print("\n".join(sorted(reasons)))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("links", type=Path)
    args.add_argument("--paycor", action="store_true", help="also read the Paycor links")
    options = args.parse_args()
    lines = options.links.read_text().split()
    asyncio.run(probe(list(dict.fromkeys(lines)), options.paycor))
