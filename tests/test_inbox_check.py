"""G19.138: an inbox request that names a check closes only when the check passes; with no check it closes as before."""
import json
import sys

import pytest

from inbox_labels import LABELS  # noqa: E402

from fieldkit.autopilot import inbox

from test_review import env  # noqa: F401


@pytest.fixture(autouse=True)
def ledger(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(inbox, "ledger_file", lambda: env / "ledger.jsonl")


def _item(check):
    n = 1 + max([int(p.stem.split("-")[0]) for p in inbox.INBOX.glob("*.json")] or [0])
    it = {"n": n, "kind": "hardline", "title": "T", "why": "W", "command": "", "state": "open", "check": check}
    inbox.INBOX.mkdir(parents=True, exist_ok=True)
    (inbox.INBOX / f"{n:04d}-hardline.json").write_text(json.dumps(it), encoding="utf-8")
    return n


def test_a_failing_check_keeps_the_request_open():
    n = _item(f'"{sys.executable}" -c "raise SystemExit(1)"')
    it = inbox.done(n, "the window opened")
    assert it["state"] == "open" and "check" in it["failed"] and n


def test_a_passing_check_closes_it():
    assert inbox.done(_item(f'"{sys.executable}" -c "pass"'))["state"] == "done"


def test_no_check_behaves_as_before():
    assert inbox.done(_item(""))["state"] == "done"


def test_a_check_that_cannot_start_is_not_a_pass():
    assert "could not run" in inbox.check_problem("no-such-program-xyz --a")
