import time
from typing import Any

import pytest
from fakeweb import FakeWeb
from fastapi.testclient import TestClient
from test_ats import DESCRIPTION, ashby_row

from scraper.app import create_app
from scraper.models import Jobs

BOARD = "ashby:acme:Acme"
FEED = "https://api.ashbyhq.com/posting-api/job-board/acme?includeCompensation=true"


def site(delay: float = 0) -> FakeWeb:
    web = FakeWeb(delay=delay)
    web.json(FEED, {"jobs": [ashby_row(), ashby_row(id="zzz", title="Senior Software Engineer")]})
    web.page("https://jobs.ashbyhq.com/acme/abc-123/application")
    web.page("https://jobs.ashbyhq.com/acme/abc-123")
    return web


def wait_until_done(client: TestClient, run_id: str) -> dict[str, Any]:
    for _ in range(500):
        body: dict[str, Any] = client.get(f"/v1/runs/{run_id}").json()
        if body["status"] != "running":
            return body
        time.sleep(0.01)
    pytest.fail("run did not finish")


def test_a_run_finds_jobs_and_serves_them() -> None:
    app = create_app(client=site().client(), boards=[BOARD])
    with TestClient(app) as client:
        assert client.get("/v1/jobs").json() == {"version": 1, "jobs": []}
        started = client.post("/v1/runs")
        assert started.status_code == 202
        run = wait_until_done(client, started.json()["id"])
        assert run["status"] == "done"
        assert (run["done"], run["total"], run["checked"], run["jobs"]) == (1, 1, 2, 1)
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


def test_boards_can_be_given_in_the_request() -> None:
    web = site()
    web.json("https://api.ashbyhq.com/posting-api/job-board/other?includeCompensation=true", {})
    app = create_app(client=web.client(), boards=["ashby:ignored:Ignored"])
    with TestClient(app) as client:
        run_id = client.post("/v1/runs", json={"boards": [BOARD, "ashby:other:Other"]}).json()["id"]
        run = wait_until_done(client, run_id)
    assert run["total"] == 2 and run["failed"] == ["Other"]  # {} is not a job list
    assert not any("ignored" in url for url in web.requests)


def test_a_failed_board_is_listed_and_the_run_still_completes() -> None:
    app = create_app(client=site().client(), boards=[BOARD, "ashby:gone:Gone"])
    with TestClient(app) as client:
        run = wait_until_done(client, client.post("/v1/runs").json()["id"])
    assert run["status"] == "done" and run["failed"] == ["Gone"] and run["jobs"] == 1


def test_a_second_run_while_one_is_running_returns_the_same_run() -> None:
    app = create_app(client=site(delay=0.05).client(), boards=[BOARD])
    with TestClient(app) as client:
        first = client.post("/v1/runs").json()
        again = client.post("/v1/runs").json()
        assert again["id"] == first["id"] and again["status"] == "running"
        wait_until_done(client, first["id"])
        assert client.post("/v1/runs").json()["id"] != first["id"]


def test_unknown_run_is_404() -> None:
    with TestClient(create_app(client=site().client(), boards=[])) as client:
        assert client.get("/v1/runs/nope").status_code == 404


def test_default_boards_come_from_boards_txt() -> None:
    web = FakeWeb()
    with TestClient(create_app(client=web.client())) as client:
        run = wait_until_done(client, client.post("/v1/runs").json()["id"])
    assert run["total"] > 100 and len(run["failed"]) == run["total"]  # nothing is routed: all fail
