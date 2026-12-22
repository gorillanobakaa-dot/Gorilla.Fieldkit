"""The ledger keeps the `ROWS:` line of a job's report (2026-12-22: it was cut off and finished rows started again)."""
import pytest

from fieldkit.lifecycle import roles, slotfill, tasks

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
    most = roles.load()["report"]["max_words"]
    assert most == 2000                                  # the owner's number
    kept = tasks.kept_note("word " * 5000 + ROWS)
    assert most - 5 <= len(kept.split()) <= most and kept.endswith(ROWS)
    assert most - 5 <= len(tasks.kept_note("word " * 5000).split()) <= most and tasks.kept_note(None) == ""
    assert len(tasks.kept_note("x" * 10 ** 6)) <= most * 40


def test_a_report_and_an_answer_of_the_allowed_length_are_kept_whole():
    whole = "\n".join(f"line {i}: what was done" for i in range(330))
    assert tasks.kept_note(whole) == whole
    assert roles.decide(True, "send_back", whole, 0)["why"] == whole


def test_the_reviewer_reads_the_last_round_of_a_long_task_and_a_whole_report():
    report = "done " * 1900 + "END-OF-REPORT"
    said = roles.reviewer_prompt("FIRST " + "old round " * 5000 + "ROUND 9", "START " + report, "exit 0")
    assert "FIRST" in said and "ROUND 9" in said and "START " in said and "END-OF-REPORT" in said
