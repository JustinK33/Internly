"""Settings from environment variables, so the app that launches the service can set them."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from scraper.runner import DEFAULT_CONCURRENCY

DEFAULT_INTERVAL = 900.0  # seconds between scans, same as the app's 15 minutes
DEFAULT_SIMPLIFY_INTERVAL = 4 * 3600.0  # GitHub may throttle a list that is read too often


def default_db() -> Path:
    # Same folder as the app's state.json.
    return Path.home() / "Library" / "Application Support" / "Internly" / "scraper.db"


@dataclass(frozen=True)
class Config:
    db: Path
    interval: float = DEFAULT_INTERVAL  # 0 turns the scheduler off
    concurrency: int = DEFAULT_CONCURRENCY
    retries: int = 3  # tries per request, the first included
    host_rps: float = 10.0  # requests per second to one host, 0 for no limit
    simplify_interval: float = DEFAULT_SIMPLIFY_INTERVAL  # 0 turns the Simplify list off


def from_env(env: Mapping[str, str] | None = None) -> Config:
    """SCRAPER_DB, SCRAPER_INTERVAL (seconds, 0 = off), SCRAPER_CONCURRENCY (boards at once),
    SCRAPER_RETRIES (tries per request), SCRAPER_HOST_RPS (requests per second to one host),
    SCRAPER_SIMPLIFY_INTERVAL (seconds between reads of the Simplify list, 0 = off)."""
    env = os.environ if env is None else env
    try:
        interval = float(env.get("SCRAPER_INTERVAL", DEFAULT_INTERVAL))
        concurrency = int(env.get("SCRAPER_CONCURRENCY", DEFAULT_CONCURRENCY))
        retries = int(env.get("SCRAPER_RETRIES", 3))
        host_rps = float(env.get("SCRAPER_HOST_RPS", 10))
        simplify = float(env.get("SCRAPER_SIMPLIFY_INTERVAL", DEFAULT_SIMPLIFY_INTERVAL))
    except ValueError as error:
        raise ValueError(f"bad scraper setting: {error}") from error
    if interval < 0 or concurrency < 1 or retries < 1 or host_rps < 0 or simplify < 0:
        raise ValueError(
            "SCRAPER_INTERVAL, SCRAPER_HOST_RPS and SCRAPER_SIMPLIFY_INTERVAL must be 0 or more, "
            "SCRAPER_CONCURRENCY and SCRAPER_RETRIES at least 1"
        )
    path = env.get("SCRAPER_DB")
    db = Path(path).expanduser() if path else default_db()
    return Config(db, interval, concurrency, retries, host_rps, simplify)
