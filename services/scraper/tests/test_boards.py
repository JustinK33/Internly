from datetime import UTC, datetime, timedelta
from pathlib import Path

from fakeweb import FakeWeb
from fastapi.testclient import TestClient
from test_api import config

from scraper.app import create_app
from scraper.ats import BoardResult
from scraper.boards import default_boards, former_boards
from scraper.config import DEFAULT_INTERVAL
from scraper.models import Posting
from scraper.store import Store

NOW = datetime.now(UTC)


def test_the_new_default_is_a_pruned_version_of_the_old_one() -> None:
    new, old = default_boards(), former_boards()
    assert len(old) == 174 and 0 < len(new) < 60
    assert set(new) < set(old)  # nothing new, only fewer
    assert len(set(new)) == len(new)


def test_the_boards_are_scanned_hourly_by_default() -> None:
    assert DEFAULT_INTERVAL == 3600


def posting(board: str, name: str) -> Posting:
    url = f"https://jobs.example.com/{name}"
    return Posting.model_validate(
        {
            "company": "Co",
            "title": f"Intern {name}",
            "link": url,
            "posting": url,
            "req": name,
            "source": board,
            "seen": NOW,
            "opened": NOW - timedelta(days=1),
        }
    )


def test_an_untouched_old_list_moves_to_the_new_one_and_keeps_the_right_jobs(
    tmp_path: Path,
) -> None:
    old, new = former_boards(), default_boards()
    kept, dropped = new[0], next(b for b in old if b not in new)
    store = Store(tmp_path / "s.db")
    store.seed_boards(old)
    store.apply(
        [
            BoardResult(kept, jobs=[posting(kept, "a")], checked=1, ok=True),
            BoardResult(dropped, jobs=[posting(dropped, "b")], checked=1, ok=True),
        ],
        NOW,
    )
    assert store.migrate_boards(old, new, NOW) is True
    assert store.boards() == new
    assert [i.job.req for i in store.jobs()] == ["a"]  # the dropped board's job is gone
    assert store.migrate_boards(old, new, NOW) is False  # nothing left to do
    store.close()


def test_an_edited_list_is_left_alone(tmp_path: Path) -> None:
    old, new = former_boards(), default_boards()
    store = Store(tmp_path / "s.db")
    mine = [*old, "ashby:mine:Mine"]
    store.seed_boards(mine)
    assert store.migrate_boards(old, new, NOW) is False
    assert store.boards() == mine
    store.set_boards(old[:50], NOW)
    assert store.migrate_boards(old, new, NOW) is False
    assert store.boards() == old[:50]
    store.close()


def test_the_new_default_is_left_alone(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.db")
    store.seed_boards(default_boards())
    assert store.migrate_boards(former_boards(), default_boards(), NOW) is False
    store.close()


def test_starting_the_service_moves_an_old_database_and_says_it_is_the_default(
    tmp_path: Path,
) -> None:
    db = tmp_path / "scraper.db"
    store = Store(db)
    store.seed_boards(former_boards())
    store.close()
    app = create_app(client=FakeWeb().client(), config=config(tmp_path))
    with TestClient(app) as client:
        body = client.get("/v1/sources").json()
        lines = [s["line"] for s in body["sources"] if not s["builtIn"]]
        assert lines == default_boards() and body["isDefault"] is True


def test_starting_the_service_keeps_a_list_the_user_edited(tmp_path: Path) -> None:
    store = Store(tmp_path / "scraper.db")
    store.seed_boards(["ashby:mine:Mine"])
    store.close()
    app = create_app(client=FakeWeb().client(), config=config(tmp_path))
    with TestClient(app) as client:
        body = client.get("/v1/sources").json()
        assert [s["line"] for s in body["sources"] if not s["builtIn"]] == ["ashby:mine:Mine"]
        assert body["isDefault"] is False


def test_the_app_and_the_service_start_from_the_same_list() -> None:
    swift = Path(__file__).parents[3] / "Sources" / "Internly" / "Scanner.swift"
    if not swift.exists():  # a copy of the service without the app next to it
        return
    text = swift.read_text()
    start = text.index("static let defaults")
    body = text[text.index('"""', start) + 3 : text.index('"""', text.index('"""', start) + 3)]
    assert [line.strip() for line in body.splitlines() if line.strip()] == default_boards()
