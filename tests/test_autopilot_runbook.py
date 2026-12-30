# Version: 1.0.0 · updated 26-10-18-21-20
"""fieldkit runbook: the harness runs the steps; the report comes from exit codes and log lines, not from a model."""
import json
import sys
import types

import pytest

from fieldkit.autopilot import hardlines, inbox, runbook


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(hardlines, "STATE", tmp_path / "ap")
    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "ap" / "STOP")
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "ap" / "inbox")
    from fieldkit.core import eta
    monkeypatch.setattr(eta, "HISTORY", tmp_path / "history.jsonl")
    (tmp_path / "ap").mkdir()


PY = sys.executable.replace("\\", "/")


def book(tmp_path, steps):
    p = tmp_path / "rb.md"
    p.write_text("# test runbook\n\n```runbook\n" + json.dumps({"steps": steps}) + "\n```\n", encoding="utf-8")
    return p


def ok_cmd(text="ok"):
    return f'& "{PY}" -c "print(\'{text}\')"' if sys.platform == "win32" else f'"{PY}" -c "print(\'{text}\')"'


def fail_cmd():
    return f'& "{PY}" -c "import sys; sys.exit(3)"' if sys.platform == "win32" else f'"{PY}" -c "import sys; sys.exit(3)"'


def test_steps_run_in_order_and_a_failure_stops_the_run(tmp_path):
    p = book(tmp_path, [{"id": "a", "run": ok_cmd("first")}, {"id": "b", "run": fail_cmd()},
                        {"id": "c", "run": ok_cmd(), "needs": ["b"]}])
    r = runbook.run(p, say=lambda m: None, hold=False)
    assert r["done"] == ["a"] and r["failed"] == ["b"] and not r["ok"]
    rep = p.with_suffix(".report.md").read_text(encoding="utf-8")
    assert "| a | done | 0 |" in rep and "| b | failed | 3 |" in rep and "no model wrote it" in rep


def test_a_finished_step_is_not_run_again(tmp_path):
    marker = tmp_path / "count.txt"
    cmd = (f'& "{PY}" -c "open(r\'{marker}\', \'a\').write(\'x\')"' if sys.platform == "win32"
           else f'"{PY}" -c "open(r\'{marker}\', \'a\').write(\'x\')"')
    p = book(tmp_path, [{"id": "a", "run": cmd}])
    runbook.run(p, say=lambda m: None, hold=False)
    runbook.run(p, say=lambda m: None, hold=False)
    assert marker.read_text() == "x"


def test_done_if_is_the_steps_own_evidence(tmp_path):
    p = book(tmp_path, [{"id": "a", "run": ok_cmd(), "done_if": {"file": str(tmp_path / "never.txt")}}])
    r = runbook.run(p, say=lambda m: None, hold=False)
    assert r["failed"] == ["a"]                       # exit 0 is not enough when the evidence is missing


def test_the_owners_stop_halts_between_steps(tmp_path):
    hardlines.STOP_FILE.write_text("owner: no more tests")
    p = book(tmp_path, [{"id": "a", "run": ok_cmd()}])
    r = runbook.run(p, say=lambda m: None, hold=False)
    assert r["stopped"] and r["done"] == []


def test_an_owner_step_goes_to_the_inbox_and_never_runs(tmp_path):
    p = book(tmp_path, [{"id": "publish", "owner": True, "title": "publish 158 build 2", "run": "fieldkit publish ..."},
                        {"id": "after", "run": ok_cmd()}])
    r = runbook.run(p, say=lambda m: None, hold=False)
    assert r["blocked"] == ["publish"] and r["done"] == ["after"]
    led = inbox.ledger_file()
    rows = [json.loads(l) for l in led.read_text(encoding="utf-8").splitlines()] if led.is_file() else []
    assert not inbox.items() and [r["title"] for r in rows] == ["publish 158 build 2"]   # never the owner
    runbook.run(p, say=lambda m: None, hold=False)
    assert not inbox.items()


def test_a_failed_step_with_fix_calls_the_model_once_then_tries_again(tmp_path):
    calls = []
    p = book(tmp_path, [{"id": "a", "run": fail_cmd(), "fix": True}])
    runbook.run(p, say=lambda m: None, hold=False, claude=lambda prompt, cwd=None: calls.append(prompt))
    assert len(calls) == 1 and "do not weaken a check" in calls[0]


def test_a_bad_runbook_is_refused(tmp_path):
    with pytest.raises(ValueError):
        runbook.load(book(tmp_path, [{"id": "a", "run": "x", "needs": ["z"]}]))


def test_build_harness_runbook_reads_action_and_file_and_refuses_without_a_file(tmp_path, capsys):
    # 2026-10-18 (tool-harness review): "build-harness runbook status FILE" ran the word "status" as the file
    from fieldkit import cli
    rb = tmp_path / "x.md"
    rb.write_text("```runbook\nsteps:\n  - id: a\n    run: echo hi\n```\n", encoding="utf-8")
    assert cli.main(["build-harness", "runbook", "status", str(rb)]) == 0
    assert "RUNBOOK x.md" in capsys.readouterr().out
    assert cli.main(["build-harness", "runbook", "status"]) != 0


def test_a_brief_quoting_a_fenced_log_survives_the_runbook_round_trip(tmp_path):
    """2026-11-15: a keeper fix brief quoted a CI log with ``` inside; the 3-backtick block ended early and every fix
    job died at load ("found unexpected end of stream")."""
    from fieldkit.lifecycle import tasks
    brief = 'Fix PR 496.\nLog tail:\n```\nFAILED tests/x.py::t - "quoted" \\\\ back\n```\nmore after\n'
    p = tmp_path / "t.md"
    p.write_text(tasks.runbook_text("T-1", brief, tmp_path, 30), encoding="utf-8")
    steps = runbook.load(p)["steps"] if isinstance(runbook.load(p), dict) else runbook.load(p)
    step = steps[0] if isinstance(steps, list) else steps
    assert step["agent"] == brief


class _FakeProc:
    waited = []
    pid = 2_000_000_001

    def __init__(self, *a, **k):
        pass

    def wait(self, timeout=None):
        _FakeProc.waited.append(timeout)
        return 0


def test_an_agent_step_is_never_killed_by_the_clock_but_a_command_step_keeps_its_timeout(tmp_path):
    _FakeProc.waited = []
    log = tmp_path / "l.log"
    runbook._run_step({"id": "a", "run": "x", "agent": "claude"}, log, lambda m: None, run=_FakeProc)
    runbook._run_step({"id": "b", "run": "x", "timeout": 77}, log, lambda m: None, run=_FakeProc)
    assert _FakeProc.waited == [None, 77]


def test_g19_252_a_command_step_with_no_timeout_has_no_wall_deadline(tmp_path, monkeypatch):
    from fieldkit.core import contain
    seen = []

    def fake(shell, label="", deadline_s=None, **kw):
        seen.append(deadline_s)
        return types.SimpleNamespace(rc=0, timed_out=False, leftovers=[], why="", killed=[])
    monkeypatch.setattr(contain, "run", fake)
    for step in ({"id": "a", "run": "x"}, {"id": "b", "run": "x", "timeout": 77}, {"id": "c", "run": "x", "agent": "claude"}):
        runbook._run_step(step, tmp_path / "l.log", lambda m: None)
    assert seen == [None, 77.0, None]
