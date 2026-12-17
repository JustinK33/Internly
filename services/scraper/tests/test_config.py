from pathlib import Path

import pytest

from scraper.config import DEFAULT_INTERVAL, from_env


def test_defaults() -> None:
    config = from_env({})
    assert config.interval == DEFAULT_INTERVAL == 900
    assert config.concurrency == 6
    assert config.db == Path.home() / "Library/Application Support/Internly/scraper.db"


def test_settings_come_from_the_environment() -> None:
    config = from_env(
        {"SCRAPER_DB": "~/x/s.db", "SCRAPER_INTERVAL": "60", "SCRAPER_CONCURRENCY": "3"}
    )
    assert (config.db, config.interval, config.concurrency) == (Path.home() / "x/s.db", 60, 3)


def test_zero_interval_turns_the_scheduler_off() -> None:
    assert from_env({"SCRAPER_INTERVAL": "0"}).interval == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"SCRAPER_INTERVAL": "soon"},
        {"SCRAPER_INTERVAL": "-5"},
        {"SCRAPER_CONCURRENCY": "0"},
        {"SCRAPER_CONCURRENCY": "many"},
    ],
)
def test_bad_values_are_refused(bad: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        from_env(bad)
