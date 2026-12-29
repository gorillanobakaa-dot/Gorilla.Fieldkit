"""The open-PR guard and the ci-wait wake (fieldkit/method/ci_wake.py, rotate.endcheck, rotate.hook_line).

A PR is OPEN unless gh says MERGED or CLOSED. A ci-wait counts only while its marker's process is alive.
"""
import json

import pytest

from fieldkit.method import ci_wake
from fieldkit.tokens import rotate

PR = "https://github.com/o/r/pull/7"
OTHER = "https://github.com/o/r/pull/9"
PUSHED = f"pushed 6e035510d478 (new branch) to origin/fix/x (1 commit(s)); {PR} auto-merge on"


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_CIWAIT_DIR", str(tmp_path / "ciw"))
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.setenv("DISABLE_AUTO_COMPACT", "1")   # the context rule; compaction: test_rotate_compaction.py
    monkeypatch.delenv("FIELDKIT_ROTATE", raising=False)


def test_an_open_pr_without_a_wait_fails_the_check():
    fails = ci_wake.check([PR], lambda u: "OPEN", alive=lambda p: False)
    assert len(fails) == 1 and "fieldkit ship ci-wait 7" in fails[0]


def test_a_running_wait_for_that_pr_passes():
    ci_wake.begin(7, "sess-a", pid=4242)
    assert ci_wake.check([PR], lambda u: "OPEN", alive=lambda p: p == 4242) == []


def test_a_wait_whose_process_is_gone_fails():
    ci_wake.begin(7, "sess-a", pid=4242)
    assert ci_wake.check([PR], lambda u: "OPEN", alive=lambda p: False)


def test_merged_and_closed_prs_pass_and_unknown_fails_closed():
    assert ci_wake.check([PR], lambda u: "MERGED", alive=lambda p: False) == []
    assert ci_wake.check([PR], lambda u: "CLOSED", alive=lambda p: False) == []
    assert ci_wake.check([PR], lambda u: None, alive=lambda p: False)


def test_the_finish_removes_the_marker_and_wakes_only_the_session_that_started_it():
    ci_wake.begin(7, "sess-a", pid=4242)
    line = ci_wake.end(7, "sess-a", {"state": "green", "why": "", "next": "merge it"})
    assert "CI #7 finished: GREEN" in line and "NEXT: merge it" in line
    assert ci_wake.running(7, alive=lambda p: True) is False
    assert ci_wake.take("sess-b") == []
    assert ci_wake.take("sess-a") == [line]
    assert ci_wake.take("sess-a") == []                                  # read once


def test_the_wake_reaches_the_session_at_its_next_hook(tmp_path):
    t = tmp_path / "sess-hook.jsonl"
    t.write_text("", encoding="utf-8")
    line = ci_wake.end(7, "sess-hook", {"state": "red", "why": "tests failed"})
    out = rotate.hook_line({"transcript_path": str(t), "hook_event_name": "PostToolUse"}, "PostToolUse")
    assert out == line


def test_endcheck_fails_on_an_open_pr_the_session_mentioned(tmp_path):
    t = tmp_path / "projects" / "p" / "sess-end.jsonl"
    t.parent.mkdir(parents=True)
    rows = [{"type": "user", "timestamp": "2026-11-03T10:00:00Z", "cwd": "C:/work",
             "message": {"content": f"Opened {PUSHED}"}},
            {"type": "assistant", "timestamp": "2026-11-03T10:01:00Z", "cwd": "C:/work",
             "message": {"id": "m1", "model": "claude-opus-5-5", "stop_reason": "end_turn", "content": [],
                         "usage": {"input_tokens": 1, "output_tokens": 1}}}]
    t.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    ok, fails = rotate.endcheck(str(t), state_fn=lambda u: "OPEN", alive=lambda p: False)
    assert ok is False and fails
    ci_wake.begin(7, "sess-end", pid=99)
    assert rotate.endcheck(str(t), state_fn=lambda u: "OPEN", alive=lambda p: True) == (True, [])


def _stop_transcript(tmp_path, name="sess-stop"):
    t = tmp_path / "projects" / "p" / f"{name}.jsonl"
    t.parent.mkdir(parents=True)
    rows = [{"type": "user", "timestamp": "2026-11-03T10:00:00Z", "cwd": "C:/work", "message": {"content": f"Opened {PUSHED}"}},
            {"type": "assistant", "timestamp": "2026-11-03T10:01:00Z", "cwd": "C:/work",
             "message": {"id": "m1", "model": "claude-opus-5-5", "stop_reason": "end_turn", "content": [],
                         "usage": {"input_tokens": 1, "output_tokens": 1}}}]
    t.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return t


def _stop(t, state, active=False, capsys=None, alive=lambda p: False):
    import io
    stdin = io.StringIO(json.dumps({"transcript_path": str(t), "stop_hook_active": active}))
    assert rotate.stop_hook(stdin, state_fn=lambda u: state, alive=alive) == 0
    return capsys.readouterr()


def test_stop_hook_blocks_only_a_really_open_pr(tmp_path, capsys):
    t = _stop_transcript(tmp_path)
    out = _stop(t, "OPEN", capsys=capsys)
    assert json.loads(out.out)["decision"] == "block" and PR in json.loads(out.out)["reason"]
    assert _stop(t, "MERGED", capsys=capsys).out == ""
    unknown = _stop(t, None, capsys=capsys)
    assert unknown.out == "" and "unknown" in unknown.err                 # a note, no block
    assert _stop(t, "OPEN", active=True, capsys=capsys).out == ""         # no loop
    ci_wake.begin(7, "sess-stop", pid=99)
    assert _stop(t, "OPEN", capsys=capsys, alive=lambda p: True).out == ""   # a ci-wait is running


def test_stop_hook_never_raises(capsys):
    import io
    assert rotate.stop_hook(io.StringIO("not json")) == 0
    assert rotate.stop_hook(io.StringIO(json.dumps({"transcript_path": "/no/such.jsonl"}))) == 0


def test_endcheck_ignores_a_pr_the_session_only_mentioned(tmp_path):
    # I-16: #345 belonged to another worker; the session only read its URL, yet the turn end was blocked 6 times
    t = tmp_path / "projects" / "p" / "sess-men.jsonl"
    t.parent.mkdir(parents=True)
    rows = [{"type": "user", "timestamp": "2026-11-03T10:00:00Z", "cwd": "C:/work",
             "message": {"content": f"Opened {PUSHED}; also see {OTHER}"}},
            {"type": "assistant", "timestamp": "2026-11-03T10:01:00Z", "cwd": "C:/work",
             "message": {"id": "m1", "model": "claude-opus-5-5", "stop_reason": "end_turn", "content": [],
                         "usage": {"input_tokens": 1, "output_tokens": 1}}}]
    t.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    seen = []
    ok, fails = rotate.endcheck(str(t), state_fn=lambda u: seen.append(u) or "OPEN", alive=lambda p: False)
    assert seen == [PR] and len(fails) == 1 and OTHER not in fails[0]


def test_a_ci_wait_that_ended_unproven_clears_the_end_check_and_a_new_wait_reopens_it():
    assert ci_wake.check([PR], lambda u: "OPEN", alive=lambda p: False)
    ci_wake.begin(7, "sess-a", pid=4242)
    ci_wake.end(7, "sess-a", {"state": "unproven", "why": "red not proven this branch's"})
    assert ci_wake.check([PR], lambda u: "OPEN", alive=lambda p: False) == []
    ci_wake.begin(7, "sess-a", pid=4242)
    ci_wake.end(7, "sess-a", {"state": "red"})
    assert ci_wake.check([PR], lambda u: "OPEN", alive=lambda p: False)


def test_a_green_pr_waiting_for_the_merge_train_passes_but_ci_that_runs_or_is_red_does_not():
    ci_wake.begin(7, "sess-a", pid=4242)
    ci_wake.end(7, "sess-a", {"ok": True, "state": "green", "train": {"limit_min": 30}, "head": "abc"})
    assert ci_wake.check([PR], lambda u: "OPEN", alive=lambda p: False) == []
    ci_wake.begin(7, "sess-a", pid=4242)                      # a new wait reopens it
    ci_wake.end(7, "sess-a", {"ok": False, "state": "red", "train": {"limit_min": 30}})
    assert ci_wake.check([PR], lambda u: "OPEN", alive=lambda p: False)
    ci_wake.end(9, "sess-a", {"ok": True, "state": "green"})  # green, not for the train: nothing handed over
    assert ci_wake.check([OTHER], lambda u: "OPEN", alive=lambda p: False)


def test_a_process_number_is_not_found_inside_a_longer_one(monkeypatch):
    import subprocess
    import sys
    monkeypatch.setitem(sys.modules, "psutil", None)                 # the way without psutil
    monkeypatch.setattr(ci_wake.os, "name", "nt")
    monkeypatch.setattr(ci_wake.fkproc, "run", lambda *a, **k: subprocess.CompletedProcess(
        a, 0, '"python.exe","1234","Console","1","12,345 K"\n', ""))
    assert ci_wake.pid_alive(1234) and not ci_wake.pid_alive(123) and not ci_wake.pid_alive(12)


def test_a_wait_marker_whose_number_went_to_a_later_program_is_no_running_wait():
    """G19.499 step 5: this process was started long after a marker written in 2000 with its number."""
    import json
    import os
    ci_wake.begin(9, "sess-reuse", pid=os.getpid())
    assert ci_wake.running(9) is True                                    # the case: marker and program agree
    f = ci_wake.waits_dir() / "pr-9.json"
    m = json.loads(f.read_text(encoding="utf-8"))
    m["started"] = "2000-01-01 00:00:00"
    f.write_text(json.dumps(m), encoding="utf-8")
    assert ci_wake.running(9) is False
    assert ci_wake.number_reused({"pid": os.getpid(), "started": "garbage"}) is False   # unread: never called gone
