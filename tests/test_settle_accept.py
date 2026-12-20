"""G15.4: a job settled from its log (process gone, `exit 0`, a done: line) is still only the worker's claim.

2026-12-20: the OpenCode 0.1.187 publish job carried --accept, wrote "0.1.187 is not published" and was settled
`done` because tasks.settle() skipped the acceptance gate that tasks.report() runs. These tests fail if it skips again.
"""
import pytest

from fieldkit.lifecycle import tasks


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "room").mkdir()
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")


def _log(tmp_path, note):
    p = tmp_path / "run.log"
    p.write_text(f'{{"ok": true}}\nwork exit 0 done: {note}\nexit 0\n', encoding="utf-8")
    return str(p)


def _task(tmp_path, note, accept="true"):
    t = {"id": "T1", "status": "started", "on": "here", "pid": 41, "log": _log(tmp_path, note), "title": "x"}
    if accept:
        t["accept"] = accept
    return {"T1": t}


def test_a_log_done_whose_acceptance_fails_is_failed_not_done(tmp_path):
    led = _task(tmp_path, "0.1.187 is not published")
    seen = []

    def gate(tid, task, note):
        seen.append((tid, task["accept"], note))
        return {"kind": "send_back", "why": "the acceptance command failed"}

    assert tasks.settle(led, alive=lambda pid: False, gate_fn=gate) == ["T1"]
    assert seen == [("T1", "true", "0.1.187 is not published")]
    assert led["T1"]["status"] == "failed"
    assert led["T1"]["verdict"] == "send_back" and led["T1"]["failures"] == 1
    assert "worker said: 0.1.187 is not published" in led["T1"]["note"]
    assert tasks.ledger()["T1"]["status"] == "failed"              # the ledger line says failed too


def test_a_log_done_whose_acceptance_passes_stays_done(tmp_path):
    led = _task(tmp_path, "merged")
    tasks.settle(led, alive=lambda pid: False, gate_fn=lambda tid, task, note: {"kind": "pass", "why": "ok"})
    assert led["T1"]["status"] == "done" and led["T1"]["verdict"] == "pass" and led["T1"]["failures"] == 0


def test_a_log_done_without_an_acceptance_command_is_not_gated(tmp_path):
    led = _task(tmp_path, "merged", accept=None)

    def gate(*a):
        raise AssertionError("no acceptance command: no gate")

    tasks.settle(led, alive=lambda pid: False, gate_fn=gate)
    assert led["T1"]["status"] == "done" and "verdict" not in led["T1"]


def test_a_checkpoint_done_whose_acceptance_fails_is_failed_not_done(tmp_path, monkeypatch):
    # 2026-12-20: the acceptance job was settled done from CHECKPOINT.json while its PR 2073 was red
    led = {"T2": {"id": "T2", "status": "started", "on": "here", "pid": 42, "log": "", "title": "x", "accept": "true"}}
    monkeypatch.setattr(tasks, "_checkpoint_done", lambda t: True)
    gate = lambda tid, task, note: {"kind": "send_back", "why": "PR 2073 is red"}
    assert tasks.settle(led, alive=lambda pid: False, merged=lambda *a: "", gate_fn=gate) == ["T2"]
    assert led["T2"]["status"] == "failed" and led["T2"]["source"] == "checkpoint"
    assert "PR 2073 is red" in led["T2"]["note"] and tasks.ledger()["T2"]["status"] == "failed"


def test_a_merged_pr_done_whose_acceptance_fails_is_failed_not_done(tmp_path, monkeypatch):
    led = {"T3": {"id": "T3", "status": "started", "on": "here", "pid": 43, "log": "", "title": "x", "accept": "true"}}
    monkeypatch.setattr(tasks, "merged_pr", lambda log, merged: "https://github.com/o/r/pull/9")
    gate = lambda tid, task, note: {"kind": "send_back", "why": "the release page has no installers"}
    tasks.settle(led, alive=lambda pid: False, gate_fn=gate)
    assert led["T3"]["status"] == "failed" and led["T3"]["source"] == "merged-pr"
    assert led["T3"]["pr"] == "https://github.com/o/r/pull/9"
