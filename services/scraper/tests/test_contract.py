import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from scraper.app import create_app
from scraper.config import Config
from scraper.models import Jobs

CONTRACT = Path(__file__).parents[1] / "contract"


def test_sample_round_trips_exactly() -> None:
    # The sample is what the Swift test decodes, so the model must emit exactly this shape.
    sample = json.loads((CONTRACT / "jobs.sample.json").read_text())
    jobs = Jobs.model_validate(sample)
    emitted = json.loads(jobs.model_dump_json(by_alias=True))
    # Fields left unset in the sample come back as defaults, so compare only what the sample has.
    assert subset(sample, emitted)


def test_committed_schema_matches_model() -> None:
    committed = json.loads((CONTRACT / "jobs.schema.json").read_text())
    assert committed == Jobs.model_json_schema(by_alias=True), (
        "run: .venv/bin/python -m scraper.schema"
    )


def test_api(tmp_path: Path) -> None:
    client = TestClient(create_app(boards=[], config=Config(db=tmp_path / "s.db", interval=0)))
    assert client.get("/v1/health").json()["status"] == "ok"
    body = client.get("/v1/jobs").json()
    assert body == {"version": 1, "jobs": []}
    Jobs.model_validate(body)


def test_no_application_data_in_contract() -> None:
    fields = set(Jobs.model_json_schema(by_alias=True)["$defs"]["Posting"]["properties"])
    app_owned = {"stage", "applied", "response", "changed", "statusChangedAt", "path", "hidden"}
    assert not fields & app_owned


def subset(expected: Any, actual: Any) -> bool:  # noqa: ANN401
    if isinstance(expected, dict):
        return all(k in actual and subset(v, actual[k]) for k, v in expected.items())
    if isinstance(expected, list):
        pairs = zip(expected, actual, strict=len(expected) == len(actual))
        return len(expected) == len(actual) and all(subset(e, a) for e, a in pairs)
    return bool(expected == actual)
