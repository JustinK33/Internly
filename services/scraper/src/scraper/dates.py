"""Posting date from a page's JSON-LD, ported from `Scanner.postingDate` in Scanner.swift."""

import json
import re
from datetime import UTC, datetime, timedelta, timezone

from scraper.rules import plain
from scraper.text import key

_SCRIPT = re.compile(r"<script\b[^>]*application/ld\+json[^>]*>.*?</script>", re.I | re.S)
_DAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_INSTANT = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(\.\d+)?(Z|[+-]\d{2}(?::?\d{2})?)"
)


def _day(value: str) -> datetime | None:
    """A date with no time is a calendar day. Local midnight, since UTC midnight is the evening
    before in the US."""
    match = _DAY.fullmatch(value)
    if not match:
        return None
    year, month, day = map(int, match.groups())
    try:
        return datetime(year, month, day).astimezone()
    except ValueError:
        return None


def instant(value: str) -> datetime | None:
    match = _INSTANT.fullmatch(value)
    if not match or ("." in value) != bool(match[7]):
        return None
    year, month, day, hour, minute, second = map(int, match.groups()[:6])
    zone = match[8]
    try:
        # Swift's formatter accepts hour 24, and nothing past it.
        if hour > 24 or minute > 59 or second > 59:
            return None
        moment = datetime(year, month, day, hour % 24, minute, second) + timedelta(days=hour // 24)
        if zone == "Z":
            return moment.replace(tzinfo=UTC)
        digits = zone[1:].replace(":", "")
        offset = timedelta(hours=int(digits[:2]), minutes=int(digits[2:] or 0))
        return moment.replace(tzinfo=timezone(-offset if zone[0] == "-" else offset))
    except ValueError:
        return None


def posting_date(page: str, title: str, now: datetime) -> datetime | None:
    """The posted date of the JobPosting whose title is `title`, if it is not in the future."""
    for script in _SCRIPT.findall(page):
        start, end = script.find(">"), script.rfind("<")
        if start >= end:
            continue
        try:
            item = json.loads(script[start + 1 : end])
        except ValueError:
            continue
        if not isinstance(item, dict) or item.get("@type") != "JobPosting":
            continue
        name, value = item.get("title"), item.get("datePosted")
        if not isinstance(name, str) or key(plain(name)) != key(title):
            continue
        if not isinstance(value, str):
            continue
        found = _day(value) if re.search(r"^\d{4}-\d{2}-\d{2}$", value) else instant(value)
        if found is not None and found <= now:
            return found
    return None


FRESH = timedelta(days=7)  # postings older than this are not taken in, and the app deletes them


def fresh(moment: datetime, now: datetime) -> bool:
    """Is a posting that went up at `moment` still within the week the app keeps?"""
    return now - moment <= FRESH
