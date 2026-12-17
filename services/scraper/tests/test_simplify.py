import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from fakeweb import FakeWeb
from fastapi.testclient import TestClient

from scraper import simplify
from scraper.app import create_app
from scraper.ats import BoardResult
from scraper.config import Config
from scraper.fetch import FeedError, Http
from scraper.models import Posting
from scraper.store import Store

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def row(**changes: Any) -> dict[str, Any]:  # noqa: ANN401
    """An entry as the list has them, posted a day ago."""
    base: dict[str, Any] = {
        "source": "Simplify",
        "category": "Software",
        "company_name": "Notion",
        "id": "37f29c1c-945f-4e13-8bd8-5361bc6de5c8",
        "title": "Software Engineer Intern - Frontend",
        "active": True,
        "terms": ["Summer 2027"],
        "date_updated": int((NOW - timedelta(hours=2)).timestamp()),
        "date_posted": int((NOW - timedelta(days=1)).timestamp()),
        "url": "https://jobs.example.com/notion/frontend",
        "locations": ["NYC"],
        "company_url": "https://simplify.jobs/c/Notion",
        "is_visible": True,
        "sponsorship": "Other",
        "degrees": ["Bachelor's", "Master's"],
    }
    return {**base, **changes}


def test_a_listing_becomes_a_posting_with_its_posted_date_and_location() -> None:
    entry = simplify.candidate(row(locations=["NYC", "Toronto, ON, Canada", "Austin, TX"]))
    assert entry is not None
    posting = entry.posting
    assert posting.company == "Notion" and posting.title == "Software Engineer Intern - Frontend"
    assert posting.link == posting.posting == "https://jobs.example.com/notion/frontend"
    assert posting.location == "NYC; Austin, TX"  # only the US ones
    assert posting.source == simplify.LINE
    assert posting.opened == NOW - timedelta(days=1)
    assert posting.pay == "" and posting.mode == "Unspecified"


@pytest.mark.parametrize(
    ("changes", "kept"),
    [
        ({}, True),
        ({"active": False}, False),
        ({"is_visible": False}, False),
        ({"category": "Hardware"}, False),
        ({"category": "Product"}, False),
        ({"category": "AI/ML/Data"}, True),
        ({"category": "Quant"}, True),
        ({"category": "Software Engineering"}, True),
        ({"locations": ["Toronto, ON, Canada"]}, False),
        ({"locations": ["London, UK"]}, False),
        ({"locations": ["LA"]}, True),
        ({"locations": ["North Carolina"]}, True),
        ({"locations": ["Remote"]}, True),
        ({"locations": ["Remote, Canada"]}, False),
        ({"locations": []}, False),
        ({"degrees": ["PhD"]}, False),
        ({"degrees": ["Master's", "PhD"]}, False),
        ({"degrees": ["MBA"]}, False),
        ({"degrees": []}, True),
        ({"degrees": ["Associate's"]}, True),
        ({"url": "http://jobs.example.com/x"}, False),
        ({"url": ""}, False),
        ({"title": ""}, False),
        ({"date_posted": None}, False),
    ],
)
def test_what_is_kept(changes: dict[str, Any], kept: bool) -> None:
    assert (simplify.candidate(row(**changes)) is not None) is kept


def test_remote_listings_say_so() -> None:
    entry = simplify.candidate(row(locations=["Remote in USA"]))
    assert entry is not None and entry.posting.mode == "Remote"


def kept(rows: list[dict[str, Any]], now: datetime = NOW) -> list[tuple[str, str]]:
    web = FakeWeb()
    served(web, rows)
    result = asyncio.run(simplify.Feed().read(web.http(), now))
    return sorted((p.title, p.session) for p in result.jobs)


def test_the_session_is_the_earliest_term_in_the_window() -> None:
    rows = [
        row(title="a", terms=["Summer 2027"]),
        row(title="b", terms=["Fall 2027", "Summer 2027", "Spring 2027"]),
        row(title="c", terms=["Fall 2026"]),  # already started
        row(title="d", terms=["Summer 2026", "Winter 2027"]),  # one past term, one coming
        row(title="e", terms=["N/A"]),
        row(title="f", terms=[]),
        row(title="g", terms=["Winter 2028"]),  # more than a year away
    ]
    assert kept(rows) == [
        ("a", "Summer 2027"),
        ("b", "Spring 2027"),
        ("d", "Winter 2027"),
    ]


def test_the_window_moves_with_the_date() -> None:
    rows = [
        row(title=t, terms=[t])
        for t in (
            "Winter 2027",
            "Spring 2027",
            "Summer 2027",
            "Fall 2027",
            "Winter 2028",
            "Spring 2028",
            "Summer 2028",
        )
    ]
    in_december = [t for t, _ in kept(rows, NOW)]
    assert in_december == ["Fall 2027", "Spring 2027", "Summer 2027", "Winter 2027"]
    april = datetime(2027, 4, 1, 12, tzinfo=UTC)
    assert [t for t, _ in kept(rows, april)] == [
        "Fall 2027",
        "Spring 2028",
        "Summer 2027",
        "Winter 2028",
    ]


def test_a_file_that_is_not_a_list_is_refused() -> None:
    with pytest.raises(ValueError):
        simplify.parse(b'{"not": "a list"}')
    with pytest.raises(ValueError):
        simplify.parse(b"[1, 2]")
    with pytest.raises(ValueError):
        simplify.parse(b'[{"company_name": "cut off')


# Reading the file


def served(web: FakeWeb, rows: list[dict[str, Any]], etag: str | None = '"v1"') -> None:
    headers = {"etag": etag} if etag else {}
    body = json.dumps(rows).encode()

    def respond() -> httpx.Response:
        return httpx.Response(200, content=body, headers=headers)

    web.routes[simplify.URL] = respond


def test_an_unchanged_file_is_not_downloaded_again() -> None:
    web = FakeWeb()
    seen_headers: list[str | None] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("if-none-match"))
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, content=json.dumps([row()]).encode(), headers={"etag": '"v1"'})

    http = Http(httpx.AsyncClient(transport=httpx.MockTransport(handle)), host_rps=0)
    feed = simplify.Feed()
    first = asyncio.run(feed.read(http, NOW))
    second = asyncio.run(feed.read(http, NOW + timedelta(minutes=30)))
    assert seen_headers == [None, '"v1"']
    assert (
        first.ok and second.ok and len(second.jobs) == 1
    )  # the kept listings are handed over again
    del web


def test_a_changed_file_replaces_what_was_kept() -> None:
    web = FakeWeb()
    served(web, [row(), row(title="Second", url="https://jobs.example.com/b")], '"v1"')
    feed = simplify.Feed()
    http = web.http()
    assert len(asyncio.run(feed.read(http, NOW)).jobs) == 2
    served(web, [row()], '"v2"')
    assert len(asyncio.run(feed.read(http, NOW)).jobs) == 1


@pytest.mark.parametrize("setup", ["down", "garbage", "empty", "missing"])
def test_a_bad_read_fails_without_losing_what_was_kept(setup: str) -> None:
    web = FakeWeb()
    served(web, [row()])
    feed = simplify.Feed()
    http = web.http()
    assert asyncio.run(feed.read(http, NOW)).ok
    match setup:
        case "down":
            web.down(simplify.URL)
        case "garbage":
            web.routes[simplify.URL] = lambda: httpx.Response(
                200, content=b"<html>oops", headers={"etag": '"v2"'}
            )
        case "empty":
            web.routes[simplify.URL] = lambda: httpx.Response(200, content=b"")
        case "missing":
            del web.routes[simplify.URL]
    result = asyncio.run(feed.read(http, NOW))
    assert not result.ok and result.failed == "Simplify list"
    assert len(feed.rows) == 1 and feed.etag == '"v1"'  # still what was good


def test_a_missing_file_is_a_feed_error() -> None:
    web = FakeWeb()
    with pytest.raises(FeedError):
        asyncio.run(web.http().fetch_if_changed(simplify.URL, None))


# The store: one week, for every source


A = "ashby:a:A"


def posting(name: str, source: str = simplify.LINE, **changes: Any) -> Posting:  # noqa: ANN401
    url = f"https://jobs.example.com/{name}"
    base = {
        "company": "Co",
        "title": f"Intern {name}",
        "link": url,
        "posting": url,
        "req": name,
        "source": source,
        "seen": NOW,
        "opened": NOW - timedelta(days=1),
    }
    return Posting.model_validate({**base, **changes})


def read(*jobs: Posting, line: str = simplify.LINE) -> BoardResult:
    return BoardResult(line, jobs=list(jobs), checked=len(jobs), ok=True)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "scraper.db")


def reqs(store: Store, removed: bool = False) -> list[str]:
    return sorted(i.job.req for i in store.jobs(include_removed=removed))


def test_a_posting_older_than_a_week_is_never_taken_in(store: Store) -> None:
    old = NOW - timedelta(days=7, minutes=1)
    edge = NOW - timedelta(days=7)
    applied = store.apply([read(posting("old", opened=old), posting("edge", opened=edge))], NOW)
    assert applied.new == 1 and reqs(store, removed=True) == ["edge"]


def test_an_undated_posting_counts_from_when_it_was_first_seen(store: Store) -> None:
    store.apply([read(posting("a", source=A, opened=None), line=A)], NOW)
    assert reqs(store) == ["a"]
    later = NOW + timedelta(days=6)
    store.apply([read(posting("a", source=A, opened=None), line=A)], later)
    assert reqs(store) == ["a"]
    much_later = NOW + timedelta(days=8)
    store.apply([read(posting("a", source=A, opened=None), line=A)], much_later)
    assert reqs(store) == [] and reqs(store, removed=True) == ["a"]


def test_a_posting_that_grows_old_is_removed_and_does_not_come_back(store: Store) -> None:
    job = posting("a", opened=NOW - timedelta(days=5))
    store.apply([read(job)], NOW)
    later = NOW + timedelta(days=3)
    store.apply([read(job)], later)  # now eight days old, still on the list
    assert reqs(store) == []
    store.apply([read(job)], later + timedelta(minutes=30))
    assert reqs(store) == [] and reqs(store, removed=True) == ["a"]


def test_the_simplify_jobs_survive_the_user_changing_the_board_list(store: Store) -> None:
    store.seed_boards([A])
    store.apply([read(posting("a"))], NOW)
    store.set_boards(["ashby:b:B"], NOW)
    assert reqs(store) == ["a"]


def test_the_source_is_listed_as_built_in_and_is_not_an_editable_board(tmp_path: Path) -> None:
    config = Config(db=tmp_path / "s.db", interval=0, host_rps=0, simplify_interval=0)
    with TestClient(create_app(client=FakeWeb().client(), boards=[A], config=config)) as client:
        listed = client.get("/v1/sources").json()["sources"]
        assert [(s["line"], s["builtIn"]) for s in listed] == [(A, False), (simplify.LINE, True)]
        refused = client.put("/v1/sources", json={"boards": [simplify.LINE]})
        assert refused.status_code == 422


def test_old_removed_postings_are_forgotten_after_two_weeks(store: Store) -> None:
    store.apply([read(posting("a"))], NOW)
    store.apply([read()], NOW + timedelta(minutes=30))  # gone from the list: removed
    assert store.purge(NOW + timedelta(days=13)) == 0
    assert store.purge(NOW + timedelta(days=15)) == 1
    assert reqs(store, removed=True) == []


def test_a_posting_still_listed_is_never_purged(store: Store) -> None:
    job = posting("a")
    store.apply([read(job)], NOW)
    assert store.purge(NOW + timedelta(days=30)) == 0


# In the running service


def wait_for(check: Callable[[], bool], seconds: float = 5.0) -> None:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def test_the_service_reads_the_list_on_its_own_schedule(tmp_path: Path) -> None:
    web = FakeWeb()
    served(
        web,
        [
            row(),
            row(
                date_posted=int((NOW - timedelta(days=30)).timestamp()),
                url="https://jobs.example.com/old",
            ),
        ],
    )
    config = Config(db=tmp_path / "s.db", interval=0, host_rps=0, simplify_interval=0.05)
    app = create_app(client=web.client(), boards=[], config=config)
    with TestClient(app) as client:
        # The fixture row is dated relative to NOW, which is not the real clock, so make it fresh
        # by serving it again with the real time.
        real = datetime.now(UTC)
        served(
            web,
            [
                row(date_posted=int((real - timedelta(days=1)).timestamp())),
                row(
                    date_posted=int((real - timedelta(days=30)).timestamp()),
                    url="https://jobs.example.com/old",
                ),
            ],
        )
        wait_for(lambda: len(client.get("/v1/jobs").json()["jobs"]) == 1)
        [item] = client.get("/v1/jobs").json()["jobs"]
        assert item["job"]["source"] == simplify.LINE and item["job"]["location"] == "NYC"
        source = next(s for s in client.get("/v1/sources").json()["sources"] if s["builtIn"])
        assert source["jobs"] == 1 and source["lastOk"] is not None
        assert web.requests.count(simplify.URL) >= 1


def test_interval_zero_never_reads_the_list(tmp_path: Path) -> None:
    web = FakeWeb()
    served(web, [row()])
    config = Config(db=tmp_path / "s.db", interval=0, host_rps=0, simplify_interval=0)
    with TestClient(create_app(client=web.client(), boards=[], config=config)):
        import time

        time.sleep(0.2)
    assert simplify.URL not in web.requests
