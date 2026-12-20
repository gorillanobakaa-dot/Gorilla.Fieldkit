"""G15.4 zero.stuck-command-as-watcher. Mutation proof: tests/stuck_watcher_mutations.yaml
(fieldkit mutate --plan tests/stuck_watcher_mutations.yaml -- python -m pytest -q -x tests/test_stuck_watcher.py)."""
import json
import os
import time

from fieldkit.lifecycle import watchguard as w
from fieldkit.thermal import buildguard

NOW = 100000.0


def test_a_waiter_counts_even_with_old_output():
    for c in ("fieldkit task watch T-1", "fieldkit ship ci-wait", 'python -m fieldkit wait --until "x" --timeout 9'):
        assert w.check_commands([(c, NOW - 5000)], now=NOW) == []


def test_fresh_output_work_command_counts():
    assert w.check_commands([("git commit -m x", NOW - 60)], now=NOW) == []


def test_old_output_work_command_does_not_and_prints_next():
    why = w.check_commands([("git commit -m x", NOW - 700)], now=NOW)
    assert why and "NEXT: python -m fieldkit wait --until" in why[0] and "--timeout 900" in why[0]
    assert w.check_commands([("git merge origin/main", None)], now=NOW)


def test_nothing_running_is_no_refusal():
    assert w.check_commands([], now=NOW) == []


def test_transcript_finished_command_is_ignored(tmp_path):
    out = tmp_path / "o.txt"
    out.write_text("x")
    old = NOW - 5000
    os.utime(out, (old, old))
    use = {"message": {"content": [{"type": "tool_use", "id": "u1",
                                    "input": {"command": "git commit", "run_in_background": True}}]}}
    res = {"message": {"content": [{"type": "tool_result", "tool_use_id": "u1",
                                    "content": f"Command running in background with ID: b1. Output is being written to: {out}"}]}}
    tp = tmp_path / "t.jsonl"
    tp.write_text(json.dumps(use) + "\n" + json.dumps(res) + "\n")
    got = w.background_commands(str(tp))
    assert got and got[0][0] == "git commit" and got[0][1] < NOW
    tp.write_text(tp.read_text() + json.dumps({"x": "<task-id>b1</task-id><status>completed</status>"}) + "\n")
    assert w.background_commands(str(tp)) == []


def test_guard_heartbeat_names_the_step_and_stops():
    said = []
    ev = buildguard.start_heartbeat(said.append, ["git", "commit"], every=0.05, step=lambda: "pre-commit")
    time.sleep(0.3)
    ev.set()
    assert said and "pre-commit" in said[0] and "nothing is killed" in said[0]
