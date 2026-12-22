"""One check of one job at a time, and looking at the job list starts none (2026-12-22, job 8e38dd: four reviewers that
may repair worked in one worktree, because the job reported three times and every `fk task status` started a check)."""
import json
import os

import pytest

from fieldkit.lifecycle import tasks
from fieldkit.zero import anchor


@pytest.fixture(autouse=True)
def _folder(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    monkeypatch.setattr(tasks, "_room", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "board", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "honesty_of", lambda *a, **k: [])


def _started(tmp_path, **more):
    log = tmp_path / "run.log"
    log.write_text('{"ok": true}\nwork exit 0 done: merged\nexit 0\n', encoding="utf-8")
    t = {"id": "T1", "status": "started", "on": "here", "pid": 41, "log": str(log), "title": "x", "accept": "true", **more}
    tasks._append(t)
    return {"T1": dict(t)}


def _held_by_a_live_process():
    f = tasks.state_dir() / "judging" / "T1.lock"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"pid": os.getpid(), "born": anchor._born(os.getpid()), "at": 1}), encoding="utf-8")
    return f


def _no_check(*a, **k):
    raise AssertionError("a second check was started")


def test_looking_at_the_job_list_starts_no_check(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "gate", _no_check)
    led = _started(tmp_path)
    assert tasks.settle(led, alive=lambda pid: False) == []
    assert led["T1"]["awaits_check"] is True and tasks.ledger()["T1"]["status"] == "started"
    assert tasks._w("awaits_check") in tasks.lines(led, alive=lambda pid: False)[0]


def _keeper(monkeypatch, places):
    from fieldkit.lifecycle import keeper, routing
    ports, started = keeper.Ports(repo="."), []
    monkeypatch.setattr(keeper.tasks, "ingest", lambda *a: [])
    monkeypatch.setattr(keeper.tasks, "collect_jobs", lambda *a: [])
    monkeypatch.setattr(tasks, "gate", _no_check)                         # the round itself never checks
    monkeypatch.setattr(routing, "admit", lambda led: (sum(bool(t.get("checking")) for t in led.values()) < places, ""))
    monkeypatch.setattr(ports, "check_start", started.append)
    return ports, started


def test_the_keeper_starts_the_check_beside_its_round_as_far_as_places_are_free(tmp_path, monkeypatch):
    from fieldkit.lifecycle import jobpid
    monkeypatch.setattr(jobpid, "alive", lambda t, alive=None: False)
    _started(tmp_path)
    _started(tmp_path, id="T2")
    ports, started = _keeper(monkeypatch, places=1)
    ports.ledger()
    assert started == ["T1"]                                              # one place: the other waits for the next round
    _held_by_a_live_process()
    started.clear()
    ports.ledger()
    assert started == ["T2"]                                              # T1 is being checked: never a second check


def test_a_job_under_check_still_holds_its_place(tmp_path):
    from fieldkit.lifecycle import routing
    led = _started(tmp_path)
    assert routing.running(led, alive=lambda pid: False) == []
    _held_by_a_live_process()
    assert routing.running(led, alive=lambda pid: False) == [led["T1"]]


def test_the_check_of_its_own_process_writes_the_verdict(tmp_path, monkeypatch):
    from fieldkit.lifecycle import jobpid
    monkeypatch.setattr(jobpid, "alive", lambda t, alive=None: False)
    monkeypatch.setattr(tasks, "gate", lambda *a: {"kind": "pass", "why": "ok"})
    _started(tmp_path)
    assert tasks.check_ended("T1") == ["T1"] and tasks.ledger()["T1"]["verdict"] == "pass"


def test_a_second_report_and_a_second_round_do_not_check_beside_the_first(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "gate", _no_check)
    led = _started(tmp_path)
    _held_by_a_live_process()
    with pytest.raises(tasks.BeingJudged, match="already being checked"):
        tasks.report("T1", "done", reviewer=_no_check)
    assert tasks.settle(led, alive=lambda pid: False, gate_fn=_no_check) == []
    assert tasks.ledger()["T1"]["status"] == "started"


def test_a_check_whose_process_is_gone_is_taken_over(tmp_path):
    led = _started(tmp_path)
    f = _held_by_a_live_process()
    f.write_text(json.dumps({"pid": os.getpid(), "born": 1.0, "at": 1}), encoding="utf-8")      # that pid is another process now
    assert tasks.settle(led, alive=lambda pid: False, gate_fn=lambda *a: {"kind": "pass", "why": "ok"}) == ["T1"]
    assert tasks.ledger()["T1"]["status"] == "done" and not f.exists()


def test_a_job_closed_by_another_check_is_not_checked_again(tmp_path):
    led = _started(tmp_path)
    tasks._append({"id": "T1", "status": "done", "verdict": "pass", "pr": "u/1"})
    assert tasks.settle(led, alive=lambda pid: False, gate_fn=_no_check) == ["T1"]
    assert led["T1"]["verdict"] == "pass"
    assert tasks.report("T1", "done", pr="u/1", reviewer=_no_check)["verdict"] == "pass"       # the same claim again
