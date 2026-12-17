import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fakeweb import FakeWeb
from fastapi.testclient import TestClient
from test_ats import DESCRIPTION, ashby_row

from scraper.app import create_app
from scraper.config import Config
from scraper.models import Jobs

BOARD = "ashby:acme:Acme"
FEED = "https://api.ashbyhq.com/posting-api/job-board/acme?includeCompensation=true"
APPLY = "https://jobs.ashbyhq.com/acme/abc-123/application"


def site(delay: float = 0, rows: list[dict[str, Any]] | None = None) -> FakeWeb:
    web = FakeWeb(delay=delay)
    web.json(FEED, {"jobs": rows or [ashby_row(), ashby_row(id="zzz", title="Senior Engineer")]})
    web.page(APPLY)
    web.page("https://jobs.ashbyhq.com/acme/abc-123")
    return web


def config(tmp_path: Path, interval: float = 0) -> Config:
    return Config(db=tmp_path / "scraper.db", interval=interval, concurrency=6)


def wait_until_done(client: TestClient, run_id: str) -> dict[str, Any]:
    for _ in range(500):
        body: dict[str, Any] = client.get(f"/v1/runs/{run_id}").json()
        if body["status"] != "running":
            return body
        time.sleep(0.01)
    pytest.fail("run did not finish")


def scan(client: TestClient, **body: Any) -> dict[str, Any]:  # noqa: ANN401
    started = client.post("/v1/runs", json=body or None)
    assert started.status_code == 202
    return wait_until_done(client, started.json()["id"])


def test_a_run_finds_jobs_and_serves_them(tmp_path: Path) -> None:
    app = create_app(client=site().client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        assert client.get("/v1/jobs").json() == {"version": 1, "jobs": []}
        run = scan(client)
        assert run["status"] == "done"
        assert (run["done"], run["total"], run["checked"], run["jobs"]) == (1, 1, 2, 1)
        assert (run["new"], run["removed"], run["firstScan"]) == (1, 0, True)
        assert run["failed"] == [] and run["finishedAt"] is not None
        body = client.get("/v1/jobs").json()
    jobs = Jobs.model_validate(body)  # what the app will decode
    [item] = jobs.jobs
    assert item.removed_at is None
    assert (item.job.company, item.job.title, item.job.session) == (
        "Acme",
        "Software Engineer Intern",
        "Summer 2027",
    )
    assert item.job.details == DESCRIPTION
    assert "employerID" in body["jobs"][0]["job"]  # the Swift field name, not employer_id


def test_boards_can_be_given_in_the_request(tmp_path: Path) -> None:
    web = site()
    web.json("https://api.ashbyhq.com/posting-api/job-board/other?includeCompensation=true", {})
    app = create_app(client=web.client(), boards=["ashby:ignored:Ignored"], config=config(tmp_path))
    with TestClient(app) as client:
        run = scan(client, boards=[BOARD, "ashby:other:Other"])
    assert run["total"] == 2 and run["failed"] == ["Other"]  # {} is not a job list
    assert not any("ignored" in url for url in web.requests)


def test_a_failed_board_is_listed_and_the_run_still_completes(tmp_path: Path) -> None:
    app = create_app(
        client=site().client(), boards=[BOARD, "ashby:gone:Gone"], config=config(tmp_path)
    )
    with TestClient(app) as client:
        run = scan(client)
    assert run["status"] == "done" and run["failed"] == ["Gone"] and run["jobs"] == 1


def test_a_second_run_while_one_is_running_returns_the_same_run(tmp_path: Path) -> None:
    app = create_app(client=site(delay=0.05).client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        first = client.post("/v1/runs").json()
        again = client.post("/v1/runs").json()
        assert again["id"] == first["id"] and again["status"] == "running"
        wait_until_done(client, first["id"])
        assert client.post("/v1/runs").json()["id"] != first["id"]


def test_unknown_run_is_404(tmp_path: Path) -> None:
    app = create_app(client=site().client(), boards=[], config=config(tmp_path))
    with TestClient(app) as client:
        assert client.get("/v1/runs/nope").status_code == 404


def test_default_boards_seed_the_list_on_first_run(tmp_path: Path) -> None:
    with TestClient(create_app(client=FakeWeb().client(), config=config(tmp_path))) as client:
        sources = client.get("/v1/sources").json()["sources"]
        run = scan(client)
    assert len(sources) > 100
    assert run["total"] == len(sources) and len(run["failed"]) == run["total"]  # nothing routed


def test_a_job_that_leaves_the_board_is_removed_and_one_that_returns_is_revived(
    tmp_path: Path,
) -> None:
    web = site()
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        scan(client)
        first = client.get("/v1/jobs").json()["jobs"][0]["job"]["seen"]
        web.json(FEED, {"jobs": []})
        run = scan(client)
        assert (run["new"], run["removed"], run["firstScan"]) == (0, 1, False)
        assert client.get("/v1/jobs").json()["jobs"] == []
        [gone] = client.get("/v1/jobs", params={"includeRemoved": "true"}).json()["jobs"]
        assert gone["removedAt"] is not None
        web.json(FEED, {"jobs": [ashby_row()]})
        run = scan(client)
        assert (run["new"], run["removed"]) == (0, 0)
        [back] = client.get("/v1/jobs").json()["jobs"]
        assert back["removedAt"] is None and back["job"]["seen"] == first


def test_a_board_that_fails_does_not_remove_its_jobs(tmp_path: Path) -> None:
    web = site()
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        scan(client)
        web.routes.pop(FEED)  # the board now 404s
        run = scan(client)
        assert run["failed"] == ["Acme"] and run["removed"] == 0
        assert len(client.get("/v1/jobs").json()["jobs"]) == 1
        [source] = client.get("/v1/sources").json()["sources"]
        assert source["jobs"] == 1 and source["lastError"] is not None and source["lastOk"]


def test_everything_survives_a_restart(tmp_path: Path) -> None:
    web = site()
    with TestClient(create_app(client=web.client(), boards=[BOARD], config=config(tmp_path))) as c:
        run = scan(c)
        seen = c.get("/v1/jobs").json()["jobs"][0]["job"]["seen"]
    again = create_app(
        client=web.client(), boards=["ashby:ignored:Ignored"], config=config(tmp_path)
    )
    with TestClient(again) as client:
        assert client.get(f"/v1/runs/{run['id']}").json()["status"] == "done"
        assert [s["line"] for s in client.get("/v1/sources").json()["sources"]] == [BOARD]
        [item] = client.get("/v1/jobs").json()["jobs"]
        assert item["job"]["seen"] == seen


def test_jobs_since_returns_only_changes(tmp_path: Path) -> None:
    app = create_app(client=site().client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        scan(client)
        assert (
            len(client.get("/v1/jobs", params={"since": "2000-01-01T00:00:00Z"}).json()["jobs"])
            == 1
        )
        assert client.get("/v1/jobs", params={"since": "2999-01-01T00:00:00Z"}).json()["jobs"] == []


def test_dates_already_known_are_not_fetched_again(tmp_path: Path) -> None:
    web = site()
    posting_page = "https://jobs.ashbyhq.com/acme/abc-123"
    web.page(
        posting_page,
        b'<script type="application/ld+json">{"@type":"JobPosting",'
        b'"title":"Software Engineer Intern","datePosted":"2026-08-14"}</script>',
    )
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path))
    with TestClient(app) as client:
        scan(client)
        first = web.requests.count(posting_page)
        scan(client)
        assert first == 1 and web.requests.count(posting_page) == 1
        [item] = client.get("/v1/jobs").json()["jobs"]
        assert item["job"]["opened"] is not None


# Sources


def put(client: TestClient, boards: list[str]) -> Any:  # noqa: ANN401
    return client.put("/v1/sources", json={"boards": boards})


def test_the_board_list_can_be_replaced(tmp_path: Path) -> None:
    web = site()
    with TestClient(create_app(client=web.client(), boards=[BOARD], config=config(tmp_path))) as c:
        scan(c)
        response = put(c, ["ashby:other:Other", "ashby:other:Other"])
        assert response.status_code == 200
        assert [s["line"] for s in response.json()["sources"]] == ["ashby:other:Other"]
        assert c.get("/v1/jobs").json()["jobs"] == []  # Acme's job went with its board
        assert len(c.get("/v1/jobs", params={"includeRemoved": "true"}).json()["jobs"]) == 1


def test_a_bad_board_list_is_refused_whole(tmp_path: Path) -> None:
    with TestClient(
        create_app(client=site().client(), boards=[BOARD], config=config(tmp_path))
    ) as c:
        response = put(c, [BOARD, "workday:x:X", "ashby:a b:Bad"])
        assert response.status_code == 422
        assert response.json()["detail"]["invalid"] == ["workday:x:X", "ashby:a b:Bad"]
        assert [s["line"] for s in c.get("/v1/sources").json()["sources"]] == [BOARD]


def test_an_empty_board_list_is_allowed(tmp_path: Path) -> None:
    with TestClient(
        create_app(client=site().client(), boards=[BOARD], config=config(tmp_path))
    ) as c:
        assert put(c, []).json()["sources"] == []
        run = scan(c)
        assert run["status"] == "done" and run["total"] == 0


# Scheduler


def wait_for(check: Callable[[], bool], seconds: float = 5) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_the_scheduler_scans_on_its_own(tmp_path: Path) -> None:
    web = site()
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path, interval=0.2))
    with TestClient(app) as client:
        assert wait_for(lambda: web.requests.count(FEED) >= 2), (
            "expected a startup scan and a repeat"
        )
        assert len(client.get("/v1/jobs").json()["jobs"]) == 1


def test_a_fresh_database_is_not_scanned_again_at_startup(tmp_path: Path) -> None:
    web = site()
    with TestClient(create_app(client=web.client(), boards=[BOARD], config=config(tmp_path))) as c:
        scan(c)
    before = web.requests.count(FEED)
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path, interval=3600))
    with TestClient(app):
        time.sleep(0.3)
    assert web.requests.count(FEED) == before


def test_interval_zero_never_scans_by_itself(tmp_path: Path) -> None:
    web = site()
    with TestClient(create_app(client=web.client(), boards=[BOARD], config=config(tmp_path))):
        time.sleep(0.3)
    assert web.requests == []


def test_a_manual_run_and_the_scheduler_never_overlap(tmp_path: Path) -> None:
    web = site(delay=0.05)
    app = create_app(client=web.client(), boards=[BOARD], config=config(tmp_path, interval=0.1))
    with TestClient(app) as client:
        for _ in range(5):
            client.post("/v1/runs")
            time.sleep(0.07)
        time.sleep(0.3)
    assert web.max_inflight <= 2  # one board scan at a time: the feed, then one page check
