"""G19.261: a planner failure or an empty plan is a wait with a backoff, never the end of a goal; a goal stored as
blocked for one of those reasons is woken once."""
import pytest

from fieldkit.autopilot import goal, hardlines, inbox, runbook


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    st = tmp_path / "ap"
    st.mkdir()
    monkeypatch.setattr(hardlines, "STATE", st)
    monkeypatch.setattr(hardlines, "STOP_FILE", st / "STOP")
    monkeypatch.setattr(inbox, "INBOX", st / "inbox")
    monkeypatch.setattr(goal, "GOALS", tmp_path / "goals")
    monkeypatch.setattr(runbook, "JOBS", tmp_path / "jobs")
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(st))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))


def mk(tmp_path):
    goal.new({"id": "g1", "objective": "o", "cwd": str(tmp_path), "criteria": [{"id": "c1", "run": "exit 1"}]})
    return goal.load("g1")


def one_step():
    return goal.step("g1", claude=object(), run_job=object(), inbox_add=lambda *a, **k: 0, inbox_items=lambda: [],
                     now=lambda: 1000.0, say=lambda m: None)


def test_g19_261_a_planner_failure_is_a_wait_and_a_blocked_goal_wakes(tmp_path, monkeypatch):
    g, st = mk(tmp_path)
    st.update(needs_plan=True, plan_failures=2)
    goal.save_state("g1", st)
    monkeypatch.setattr(goal, "plan", lambda *a, **k: (None, "crash"))
    r = one_step()
    assert r["status"] == "waiting" and r["wait_until"] > 1000.0
    assert goal.load("g1")[1]["status"] != "blocked"
    _, st = goal.load("g1")
    st.update(status="blocked", why="the planner failed 3 times: crash")
    goal.save_state("g1", st)
    r = one_step()
    assert r["status"] != "blocked" and goal.load("g1")[1]["woken_blocked"] is True


def test_g19_261_backoff_grows_and_is_capped():
    assert goal._backoff(3) == goal.IDLE_POLL
    assert goal._backoff(4) == 2 * goal.IDLE_POLL
    assert goal._backoff(99) == 6 * 3600
