from pathlib import Path

import pytest

from scraper.config import DEFAULT_INTERVAL, from_env


def test_defaults() -> None:
    config = from_env({})
    assert config.interval == DEFAULT_INTERVAL == 3600
    assert config.concurrency == 6
    assert config.retries == 3 and config.host_rps == 10
    assert config.db == Path.home() / "Library/Application Support/Internly/scraper.db"


def test_settings_come_from_the_environment() -> None:
    config = from_env(
        {"SCRAPER_DB": "~/x/s.db", "SCRAPER_INTERVAL": "60", "SCRAPER_CONCURRENCY": "3"}
    )
    assert (config.db, config.interval, config.concurrency) == (Path.home() / "x/s.db", 60, 3)


def test_retries_and_request_rate_come_from_the_environment() -> None:
    config = from_env({"SCRAPER_RETRIES": "5", "SCRAPER_HOST_RPS": "2.5"})
    assert (config.retries, config.host_rps) == (5, 2.5)
    assert from_env({"SCRAPER_HOST_RPS": "0"}).host_rps == 0  # 0 means no spacing


def test_zero_interval_turns_the_scheduler_off() -> None:
    assert from_env({"SCRAPER_INTERVAL": "0"}).interval == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"SCRAPER_INTERVAL": "soon"},
        {"SCRAPER_INTERVAL": "-5"},
        {"SCRAPER_CONCURRENCY": "0"},
        {"SCRAPER_CONCURRENCY": "many"},
        {"SCRAPER_RETRIES": "0"},
        {"SCRAPER_RETRIES": "lots"},
        {"SCRAPER_HOST_RPS": "-1"},
        {"SCRAPER_HOST_RPS": "fast"},
    ],
)
def test_bad_values_are_refused(bad: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        from_env(bad)


def test_the_simplify_list_is_read_every_four_hours_by_default() -> None:
    assert from_env({}).simplify_interval == 4 * 3600
    assert from_env({"SCRAPER_SIMPLIFY_INTERVAL": "0"}).simplify_interval == 0
    assert from_env({"SCRAPER_SIMPLIFY_INTERVAL": "600"}).simplify_interval == 600
    with pytest.raises(ValueError):
        from_env({"SCRAPER_SIMPLIFY_INTERVAL": "-1"})
    with pytest.raises(ValueError):
        from_env({"SCRAPER_SIMPLIFY_INTERVAL": "often"})
