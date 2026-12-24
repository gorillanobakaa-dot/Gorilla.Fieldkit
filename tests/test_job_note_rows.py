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


def test_a_very_long_note_loses_its_middle_and_says_so_never_its_rows():
    most = roles.load()["report"]["max_words"]
    assert most == 2000                                  # the owner's number
    kept = tasks.kept_note("word " * 5000 + ROWS)
    assert most - 10 <= len(kept.split()) <= most and kept.endswith(ROWS) and "words left out here" in kept
    assert most - 10 <= len(tasks.kept_note("word " * 5000).split()) <= most and tasks.kept_note(None) == ""
    assert len(tasks.kept_note("x" * 10 ** 6)) <= most * 40 + 60


def test_a_report_and_an_answer_of_the_allowed_length_are_kept_whole():
    full = "\n".join(f"line {i}: what was done" for i in range(330)) + "\n" + "/a/long/path/to/a/file.py " * 300
    assert len(full.split()) > 1900 and tasks.kept_note(full) == full
    assert roles.decide(True, "send_back", full, 0)["why"] == full


def numbered(n, mark):
    return " ".join(f"{mark}{i}" for i in range(n))


@pytest.mark.parametrize("who", ["review", "repair"])
def test_the_reviewer_is_given_every_word_of_the_plan_and_of_the_report(who):
    plan, report, seen = numbered(9000, "p"), numbered(2000, "r"), []

    def claude(prompt, **kw):
        seen.append(prompt)
        return {"ok": True, "result": {"result": "VERDICT: PASS read"}}
    if who == "review":
        roles.review(plan, report, None, 0, claude=claude)
    else:
        roles.fix_itself(plan, report, "why", claude=claude, check=lambda: (True, ""))
    assert plan in seen[0] and report in seen[0]


def test_a_plan_too_long_to_give_whole_says_how_much_is_missing_and_where_it_is(tmp_path):
    brief = tmp_path / "plan.md"
    brief.write_text(numbered(30000, "p"), encoding="utf-8")
    seen = []

    def reviewer(task, result, accept, failures, cwd=None):
        seen.append(roles.reviewer_prompt(task, result, "exit 0"))
        return {"kind": "pass", "why": "ok"}
    tasks.gate("T1", {"accept": "true", "brief": str(brief)}, "done", reviewer=reviewer)
    assert f"TASK FILE: {brief}" in seen[0] and "words left out here" in seen[0]
    assert "p0 " in seen[0] and "p29999" in seen[0]


def test_the_worker_gets_the_whole_review_not_only_its_last_line():
    said = "Step 1: done.\nStep 2: not done, the test never fails.\nVERDICT: SEND_BACK step 2"
    v = roles.review("t", "r", None, 0, claude=lambda *a, **k: {"result": {"result": said}})
    assert v["kind"] == "send_back" and v["why"].startswith("step 2") and "the test never fails" in v["why"]


def test_a_report_far_too_long_still_says_which_rows_are_done():
    from fieldkit.lifecycle import roles
    said = roles.kept("start " * 900 + "\nROWS: G1.1=done\n" + "end " * 900, 100)
    assert "ROWS: G1.1=done" in said and len(said.split()) < 300
