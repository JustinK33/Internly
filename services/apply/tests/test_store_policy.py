from pathlib import Path
from typing import Any

import pytest
from factory import request

from apply.models import FormField
from apply.policy import blockers
from apply.store import Store, StoreError


def raw(path: Path) -> bytes:
    return path.read_bytes()


def test_a_run_is_claimed_once_in_order(tmp_path: Path) -> None:
    store = Store(tmp_path / "apply.db")
    first = store.add(request(), "lever")
    store.add(request(), "lever")
    claimed = store.claim()
    assert claimed and claimed[0].id == first.id and claimed[0].status == "filling"
    assert claimed[1].profile.fields["firstName"] == "Sam"
    assert claimed[1].resume and claimed[1].resume.data == b"%PDF-1.4"
    assert store.claim() and store.claim() is None


def test_personal_data_is_gone_once_the_form_is_filled(tmp_path: Path) -> None:
    db = tmp_path / "apply.db"
    store = Store(db)
    store.add(request(), "lever")
    claimed = store.claim()
    assert claimed and b"sam@example.com" in raw(db)
    app = claimed[0]
    field = FormField(label="Email", value="sam@example.com", state="filled")
    store.save(app.model_copy(update={"status": "cancelled", "fields": [field]}))
    store.close()
    assert b"sam@example.com" not in raw(db)
    assert db.stat().st_mode & 0o777 == 0o600


def test_after_a_restart_queued_runs_stay_and_open_ones_fail(tmp_path: Path) -> None:
    db = tmp_path / "apply.db"
    store = Store(db)
    open_one = store.add(request(), "lever")
    queued = store.add(request(), "lever")
    store.claim()
    store.close()
    again = Store(db)
    again.recover()
    failed = again.get(open_one.id)
    assert failed and failed.status == "failed" and "restarted" in failed.message
    claimed = again.claim()
    assert claimed and claimed[0].id == queued.id


def test_a_newer_database_is_refused(tmp_path: Path) -> None:
    import sqlite3

    with sqlite3.connect(tmp_path / "apply.db") as db:
        db.execute("PRAGMA user_version = 9")
    with pytest.raises(StoreError):
        Store(tmp_path / "apply.db")


GOOD = {"mode": "submit", "unlockedSites": ["lever"], "submitSites": ["lever"]}
FILLED = [FormField(label="Name", state="filled", required=True, source="profile")]


def reasons(
    fields: list[FormField] = FILLED,
    score: int | None = 90,
    **change: Any,  # noqa: ANN401
) -> list[str]:
    settings = request(**{**GOOD, **change}).settings
    return blockers(settings, "lever", fields, score, 0, False)


def test_submitting_is_allowed_only_when_nothing_objects() -> None:
    assert reasons() == []


@pytest.mark.parametrize(
    "change,needle",
    [
        ({"mode": "review"}, "review"),
        ({"paused": True}, "paused"),
        ({"unlockedSites": []}, "locked"),
        ({"submitSites": []}, "off for"),
        ({"dailyLimit": 0}, "limit"),
    ],
)
def test_each_setting_can_stop_it(change: dict[str, Any], needle: str) -> None:
    assert any(needle in r for r in reasons(**change))


def test_the_form_can_stop_it() -> None:
    missing = [FormField(label="Why us", state="unknown", required=True)]
    assert "Why us" in reasons(missing)[0]
    assert "No form" in reasons([])[0]
    pay = [FormField(label="Pay", state="filled", source="salary")]
    assert "salary" in reasons(pay)[0]
    essay = [FormField(label="Why", state="filled", source="saved", free_text=True)]
    assert "free text" in reasons(essay)[0]
    assert reasons(essay, holdGenerated=False) == []
    assert "score" in reasons(score=None)[0]
    assert "score" in reasons(score=59)[0]
    assert reasons(score=None, minScore=0) == []
    settings = request(**GOOD).settings  # type: ignore[arg-type]
    assert "CAPTCHA" in blockers(settings, "lever", FILLED, 90, 0, True)[0]
