"""`fieldkit task status ID --json` answers for ID alone (G19.227: the first task of the list came back for another job)."""
import json

import pytest

from fieldkit import lifecycle
from fieldkit.lifecycle import tasks, waiting, worktrees

LEDGER = {"T-1-first": {"id": "T-1-first", "status": "died"}, "T-2-second": {"id": "T-2-second", "status": "started"}}


def _quiet(monkeypatch):
    monkeypatch.setattr(tasks, "ledger", lambda *a, **k: dict(LEDGER))
    monkeypatch.setattr(tasks, "find", lambda tid: LEDGER.get(tid))
    monkeypatch.setattr(tasks, "ingest", lambda *a, **k: [])
    monkeypatch.setattr(tasks, "collect_jobs", lambda *a, **k: [])
    monkeypatch.setattr(tasks, "settle", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "budgeted_merged", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "resume_waiting", lambda *a, **k: [])
    monkeypatch.setattr(tasks, "attach_owner_actions", lambda *a, **k: None)
    monkeypatch.setattr(lifecycle, "_reap_now", lambda *a, **k: {"told": [], "kept": []})
    monkeypatch.setattr(waiting, "items", lambda *a, **k: [{"key": "w", "title": "saved"}])


def test_status_of_the_second_task_is_the_second_task(monkeypatch, capsys):
    _quiet(monkeypatch)
    assert lifecycle.cmd_task(["status", "T-2-second", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert [t["id"] for t in got] == ["T-2-second"] and got[0]["status"] == "started"


def test_status_of_an_unknown_task_says_so(monkeypatch, capsys):
    _quiet(monkeypatch)
    with pytest.raises(SystemExit) as stop:
        lifecycle.cmd_task(["status", "T-9-none", "--json"])
    assert stop.value.code == 1
    assert "no such task" in capsys.readouterr().out
