"""G19.7: no clock kills a judge or the planner; a live supervisor keeps the lock; a PASS on one sha is not run again."""
import json
import os

import pytest

from fieldkit.autopilot import goal


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setattr(goal, "GOALS", tmp_path / "goals")


def test_the_verifier_and_planner_have_no_wall_clock_limit():
    seen = {}

    def claude(prompt, **kw):
        seen.update(kw)
        return {"rc": 0, "stdout": "VERDICT: PASS ok"}

    goal.agent_check({"question": "q"}, {"id": "g1"}, claude, ".")
    assert seen["timeout"] is None
    assert goal.PLANNER_BUDGET["wall_minutes"] == 0


def test_a_live_holder_with_an_old_heartbeat_keeps_the_lock(monkeypatch):
    goal.GOALS.mkdir(parents=True)
    goal._wj(goal.GOALS / ".supervisor.lock", {"pid": os.getpid() + 1, "heartbeat": 1.0})
    monkeypatch.setattr(goal, "_holder_alive", lambda cur: True)
    ok, why = goal.lock(now=lambda: 1e9)
    assert not ok and "another supervisor runs" in why
    monkeypatch.setattr(goal, "_holder_alive", lambda cur: False)
    assert goal.lock(now=lambda: 1e9)[0]


def test_a_command_that_passed_on_the_same_sha_is_not_run_again():
    gd = goal.gdir("g1")
    gd.mkdir(parents=True)
    (gd / "verdicts.jsonl").write_text(
        json.dumps({"verdict": "PASS", "run_cmd": "x", "sha": "abc", "cwd": "d", "rc": 0}) + "\n", encoding="utf-8")
    assert goal._same_pass("g1", {"run": "x"}, "abc", "d")["cached"]
    assert goal._same_pass("g1", {"run": "x"}, "def", "d") is None
    assert goal._same_pass("g1", {"run": "y"}, "abc", "d") is None
    assert goal._same_pass("g1", {"run": "x"}, "", "d") is None
    assert goal._same_pass("g1", {"run": "x"}, "abc", "other") is None      # the same words in another folder


def test_a_pass_that_ran_nothing_still_names_its_tree(monkeypatch):
    class Tree:
        sha, failed = "abc", ""

        def label(self):
            return "origin/main abc"

    monkeypatch.setattr(goal, "_same_pass", lambda *a: {"verdict": "PASS", "cached": True})
    monkeypatch.setattr(goal, "run_check", lambda *a, **k: pytest.fail("the command ran again"))
    assert goal._run_check(Tree(), {"run": "x"}, {}, "g1", None)["tree"] == "origin/main abc"
