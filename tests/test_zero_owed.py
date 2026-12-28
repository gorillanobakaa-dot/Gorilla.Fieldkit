"""G19.460: a Zero that ends its turn with steps of its own task list not done is sent back once.

2026-12-27 18:54-19:26: Zero ended a turn with two steps not begun and stood idle for 32 minutes; the stop hook let it
pass, because the permanent Zero has no worker's end check and nothing read its own list."""
import io
import json

import pytest

from fieldkit.tokens import rotate, rotate_stop
from fieldkit.zero import owed

TOOL = "mcp__ccd_turn__update_plan"


def record(tmp_path, *calls, name="zero.jsonl", tool=TOOL):
    """A session record: one line per list call, between lines of other kinds."""
    lines = [json.dumps({"type": "user", "message": {"content": "go on"}})]
    for c in calls:
        lines.append(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "text", "text": "working"}, {"type": "tool_use", "name": tool, "input": c}]}}))
        lines.append(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "date"}}]}}))
    f = tmp_path / name
    f.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return f


def plan(*states):
    return {"items": [{"content": f"step {n}", "status": s} for n, s in enumerate(states, 1)]}


LISTS = [  # the calls of a turn -> the steps left at its end
    ([plan("in_progress", "pending", "pending")], ["step 1", "step 2", "step 3"]),
    ([plan("in_progress", "pending", "pending"), {"advance": True}], ["step 2", "step 3"]),
    ([plan("in_progress", "pending"), {"advance": True}, {"advance": True}], []),
    ([plan("in_progress", "pending", "pending"), {"done": [1, 3], "start": 2}], ["step 2"]),
    ([plan("completed", "completed")], []),
    ([plan("in_progress", "pending"), plan("completed", "in_progress", "pending")], ["step 2", "step 3"]),   # a new list replaces the old
    ([plan("in_progress"), {"done": [9], "start": 7}], ["step 1"]),          # numbers off the list change nothing
    ([], []),                                                               # the session keeps no list
]


@pytest.mark.parametrize("calls, left", LISTS)
def test_the_steps_left_are_read_from_the_sessions_own_list_calls(tmp_path, calls, left):
    assert owed.steps_left(record(tmp_path, *calls)) == left
    assert bool(owed.refusal(record(tmp_path, *calls))) is bool(left)


def test_the_list_of_another_agents_tool_counts_and_any_other_tool_does_not(tmp_path):
    todo = {"todos": [{"content": "write it", "status": "pending"}]}
    assert owed.steps_left(record(tmp_path, todo, tool="TodoWrite")) == ["write it"]
    assert owed.steps_left(record(tmp_path, plan("pending"), tool="Bash")) == []


def test_a_record_that_is_gone_or_half_written_owes_nothing_and_raises_nothing(tmp_path):
    assert owed.steps_left(tmp_path / "gone.jsonl") == []
    f = record(tmp_path, plan("in_progress", "pending"))
    f.write_bytes(b'{"type": "assistant", "message": {"content": [{"type": "tool_use", "na\n' + f.read_bytes())
    assert owed.steps_left(f) == ["step 1", "step 2"]


def test_only_the_newest_part_of_a_long_record_is_read(tmp_path):
    f = record(tmp_path, plan("in_progress", "pending"))
    old = f.read_bytes()
    f.write_bytes(old + b'{"type": "user", "message": {"content": "' + b"x" * 5000 + b'"}}\n')
    assert owed.steps_left(f, tail=2000) == [], "a list older than the part read is not this turn's"
    assert owed.steps_left(f) == ["step 1", "step 2"]


def test_the_refusal_names_the_steps_and_the_way_out(tmp_path):
    say = owed.refusal(record(tmp_path, plan("completed", "in_progress", "pending", "pending", "pending", "pending")))
    assert say.startswith("STEPS LEFT: 5 step(s)") and "step 2; step 3; step 4; step 5; and 1 more" in say
    assert "the second stop passes" in say and "in the background" in say


def stop(monkeypatch, capsys, path, zero=True, active=False, listener=True):
    monkeypatch.setattr(rotate_stop, "permanent_zero", lambda stem: zero)
    monkeypatch.setattr(rotate, "_in_background", lambda fn, *a: None)
    from fieldkit.lifecycle import keeper, watchguard
    from fieldkit.zero import autoreport
    monkeypatch.setattr(keeper, "stop_guard", lambda: "")
    monkeypatch.setattr(keeper, "hook_tick", lambda: "")
    monkeypatch.setattr(autoreport, "report", lambda call: None)
    if listener:                                      # G19.469: the alarm listener has its own tests (test_zero_listen.py)
        from fieldkit.zero import listen
        monkeypatch.setattr(listen, "listening", lambda *a, **k: True)
    monkeypatch.setattr(watchguard, "check", lambda sid, led: [])
    call = {"transcript_path": str(path), "stop_hook_active": active, "session_id": "s"}
    assert rotate.stop_hook(io.StringIO(json.dumps(call))) == 0
    return capsys.readouterr().out


def test_zero_ending_a_turn_with_steps_left_is_sent_back_once(tmp_path, monkeypatch, capsys):
    f = record(tmp_path, plan("completed", "in_progress", "pending"))
    out = json.loads(stop(monkeypatch, capsys, f))
    assert out["decision"] == "block" and "step 2; step 3" in out["reason"]
    assert stop(monkeypatch, capsys, f, active=True) == "", "the second stop passes: nothing loops"
    done = record(tmp_path, plan("completed", "completed"), name="done.jsonl")
    assert stop(monkeypatch, capsys, done) == "", "a finished list ends the turn"


def test_a_worker_ending_a_turn_with_steps_left_is_sent_back_once(tmp_path, monkeypatch, capsys):
    f = record(tmp_path, plan("completed", "pending"), name="worker.jsonl")
    out = json.loads(stop(monkeypatch, capsys, f, zero=False))
    assert out["decision"] == "block" and "STEPS LEFT: 1 step(s)" in out["reason"]


def test_a_codex_rollout_list_counts_g19_460(tmp_path):
    """Codex keeps its list in `update_plan` calls (function_call, steps under `plan`): the same refusal."""
    rows = [{"payload": {"type": "function_call", "name": "update_plan", "arguments": json.dumps(
        {"plan": [{"step": "a", "status": "completed"}, {"step": "b", "status": "pending"}]})}},
            {"payload": {"type": "function_call", "name": "shell", "arguments": "{}"}}]
    f = tmp_path / "rollout.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert owed.steps_left(f) == ["b"]
    assert "STEPS LEFT" in owed.refusal(f)
