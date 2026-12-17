"""Settings from environment variables, so the app that launches the service can set them."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from scraper.runner import DEFAULT_CONCURRENCY

DEFAULT_INTERVAL = 900.0  # seconds between scans, same as the app's 15 minutes


def default_db() -> Path:
    # Same folder as the app's state.json.
    return Path.home() / "Library" / "Application Support" / "Internly" / "scraper.db"


@dataclass(frozen=True)
class Config:
    db: Path
    interval: float = DEFAULT_INTERVAL  # 0 turns the scheduler off
    concurrency: int = DEFAULT_CONCURRENCY


def from_env(env: Mapping[str, str] | None = None) -> Config:
    """SCRAPER_DB, SCRAPER_INTERVAL (seconds, 0 = off), SCRAPER_CONCURRENCY (boards at once)."""
    env = os.environ if env is None else env
    try:
        interval = float(env.get("SCRAPER_INTERVAL", DEFAULT_INTERVAL))
        concurrency = int(env.get("SCRAPER_CONCURRENCY", DEFAULT_CONCURRENCY))
    except ValueError as error:
        raise ValueError(f"bad scraper setting: {error}") from error
    if interval < 0 or concurrency < 1:
        raise ValueError("SCRAPER_INTERVAL must be 0 or more and SCRAPER_CONCURRENCY at least 1")
    path = env.get("SCRAPER_DB")
    return Config(Path(path).expanduser() if path else default_db(), interval, concurrency)
