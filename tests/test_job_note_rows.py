"""The ledger keeps the `ROWS:` line of a job's report (2026-12-22: it was cut off and finished rows started again)."""
import pytest

from fieldkit.lifecycle import slotfill, tasks

ROWS = "ROWS: G17.25=done G17.26=partly:2352"
LONG = "G17.25 merged as c4fceb8c2. " + "What was read and why, in many words. " * 12 + ROWS


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(tasks, "_room", lambda *a: None)
    monkeypatch.setattr(tasks, "board", lambda *a: True)


def row_done():
    note = tasks.ledger()["T1"]["note"]
    return slotfill.row_done_in_note(note, "G17.25", ["G17.25", "G17.26"]), bool(slotfill.done_evidence(note, "G17.25", ["G17.25", "G17.26"]))


def test_a_reported_job_keeps_its_rows_and_their_evidence():
    assert len(LONG) > 300
    tasks._append({"id": "T1", "status": "started", "on": "here", "title": "x"})
    tasks.report("T1", "done", note=LONG)
    assert row_done() == (True, True)


def test_a_job_settled_from_its_log_keeps_them_too(tmp_path):
    log = tmp_path / "run.log"
    log.write_text(f'work: exit 0 done: {LONG}\n"ok": true\nexit 0\n', encoding="utf-8")
    led = {"T1": {"id": "T1", "status": "started", "on": "here", "pid": 42, "log": str(log), "title": "x"}}
    tasks.settle(led, alive=lambda pid: False)
    assert row_done() == (True, True)


def test_a_very_long_note_loses_its_middle_not_its_rows():
    kept = tasks.kept_note("word " * 5000 + ROWS)
    assert len(kept) <= tasks.NOTE_KEPT and kept.endswith(ROWS)
    assert len(tasks.kept_note("word " * 5000)) == tasks.NOTE_KEPT and tasks.kept_note(None) == ""
