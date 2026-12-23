"""G15.4 zero.stuck-command-as-watcher. Mutation proof: tests/stuck_watcher_mutations.yaml
(fieldkit mutate --plan tests/stuck_watcher_mutations.yaml -- python -m pytest -q -x tests/test_stuck_watcher.py)."""
import json
import os
import time

from fieldkit.lifecycle import watchguard as w
from fieldkit.thermal import buildguard

NOW = 100000.0


def test_a_silent_background_command_is_never_refused_for_its_silence():
    # G18.32.19: idle is not dead; the end of a background command wakes the session, so no turn is blocked for silence
    assert not hasattr(w, "check_commands") and not hasattr(w, "FRESH_SECONDS")
    src = (w.__file__ and open(w.__file__, encoding="utf-8").read())
    assert "still for 10 minutes" not in src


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
