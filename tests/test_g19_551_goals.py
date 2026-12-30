"""G19.551 steps 6-13: a project's own goal, the model's reminder, reached goals as floors, the learning floors."""
import json
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

from fieldkit.method import projectgoal as pg

NOW = time.mktime((2026, 12, 29, 12, 0, 0, 0, 0, -1))


def project(tmp_path, goals="", live=None):
    (tmp_path / ".git").mkdir()
    (tmp_path / "project.yaml").write_text("id: demo\n" + goals, encoding="utf-8")
    if live is not None:
        (tmp_path / "state").mkdir(exist_ok=True)
        (tmp_path / "state" / "n.json").write_text(json.dumps({"v": live}), encoding="utf-8")
    return tmp_path


PAGES = """goals:
  vision: "people read in peace"
  project: {words: "ship the manual", number: 40, unit: pages a week, read: "demo count", source: {file: n.json, field: v}}
  session: "write chapter two"
"""


def live_of(root):
    return json.loads((root / "state" / "goals" / "demo.live.json").read_text())


def test_another_project_gets_its_own_unit(tmp_path):
    root = project(tmp_path, PAGES, live=12)
    pg.tick(root, NOW)
    assert live_of(root)["line"] == "GOAL: ship the manual. Today: 12 of 40 pages a week."
    assert "pages a week" in pg.cost_ask(root) and "merges" not in pg.cost_ask(root)


def test_no_goal_still_works(tmp_path):
    root = project(tmp_path)
    assert pg.goals_of(root)[1] == {}
    assert pg.tick(root, NOW) == []
    assert pg.hook_lines(root, "s1", "SessionStart", now=NOW) == ("", "")
    assert "plain words" in pg.cost_ask(root)
    assert "no goal yet" in pg.show(root)[0]


def test_the_line_stays_under_thirty_words():
    long = " ".join(f"word{i}" for i in range(80))
    line = pg.goal_line(long, 12, 40, "pages a week")
    assert len(line.split()) <= 30 and line.endswith("Today: 12 of 40 pages a week.")
    assert pg.goal_line("x", None, 40, "pages").endswith("Today: not measured yet.")


def test_a_reached_goal_leaves_the_line_and_becomes_a_floor(tmp_path):
    root = project(tmp_path, PAGES.replace("pages a week,", "pages,").replace("pages a week", "pages"), live=45)
    assert pg.tick(root, NOW) == []
    mem = json.loads((root / "state" / "goals" / "demo.json").read_text())
    assert mem["done"][0]["date"] == "2026-12-29" and "reached-ship-the-manual" in mem["floors"]
    assert live_of(root)["line"] == ""
    (root / "state" / "n.json").write_text(json.dumps({"v": 31}))          # it falls under what was reached
    alarms = pg.tick(root, NOW + 2 * 3600)
    assert alarms[0][1] == "ship the manual was reached on 2026-12-29 and is now at 31."
    assert pg.lift(root, "reached-ship-the-manual") == "floor reached-ship-the-manual lifted"
    assert pg.tick(root, NOW + 4 * 3600) == []


def test_a_rate_goal_is_filed_only_by_the_person(tmp_path):
    root = project(tmp_path, PAGES.replace("number: 40,", "number: 40, period: day,"), live=99)
    pg.tick(root, NOW)
    assert not json.loads((root / "state" / "goals" / "demo.json").read_text())["done"]
    assert "filed done" in pg.person_reached(root, NOW)
    assert json.loads((root / "state" / "goals" / "demo.json").read_text())["done"][0]["date"] == "2026-12-29"


def test_a_new_session_shows_the_carried_goal_and_never_asks(tmp_path):
    root = project(tmp_path, PAGES, live=12)
    pg.set_session(root, "write chapter three")
    pg.tick(root, NOW)
    goal, carry = pg.hook_lines(root, "new", "SessionStart", now=NOW)
    assert carry == "Goal carried over: write chapter three. Still this? Enter = yes." and goal.startswith("GOAL:")
    assert "?" not in goal


def test_the_model_is_reminded_every_ten_turns_and_after_a_start(tmp_path):
    root = project(tmp_path, PAGES, live=12)
    pg.tick(root, NOW)
    seen = [bool(pg.hook_lines(root, "s", "UserPromptSubmit", now=NOW)[0]) for _ in range(21)]
    assert [i + 1 for i, s in enumerate(seen) if s] == [1, 11, 21]
    assert pg.hook_lines(root, "s", "SessionStart", now=NOW)[0]            # also after a compaction
    assert "not measured yet" in pg.hook_lines(root, "s", "SessionStart", now=NOW + 3600)[0]   # a cache over 15 minutes


def test_the_hook_starts_no_program(tmp_path, monkeypatch):
    root = project(tmp_path, PAGES, live=12)
    pg.tick(root, NOW)

    def boom(*a, **k):
        raise AssertionError("a program was started")
    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "run", boom)
    assert pg.hook_lines(root, "s", "SessionStart", now=NOW)[0]


FLOORS = """goals:
  floors:
    - {id: a, words: "mistakes without a record", number: 0, dir: max, source: {call: "fieldkit.method.learncounts:unrecorded"}}
    - {id: b, words: "rules without a test", number: null, dir: max, source: {file: n.json, field: v}}
"""


def test_a_count_that_cannot_be_read_is_not_measured_never_zero(tmp_path):
    root = project(tmp_path, FLOORS, live=75)
    assert pg.tick(root, NOW) == []
    assert pg.read_source({"call": "fieldkit.method.learncounts:unrecorded"}, root) is None
    assert "now not measured yet" in "\n".join(pg.show(root))


def test_a_may_only_shrink_floor_seeds_then_alarms_on_growth(tmp_path):
    root = project(tmp_path, FLOORS, live=75)
    pg.tick(root, NOW)
    (root / "state" / "n.json").write_text(json.dumps({"v": 70}))
    assert pg.tick(root, NOW + 2 * 3600) == []                             # shrinks: the floor follows
    (root / "state" / "n.json").write_text(json.dumps({"v": 72}))
    assert pg.tick(root, NOW + 4 * 3600)[0][1].endswith("is now at 72.")


def test_the_four_counts_read_the_existing_counters():
    from fieldkit.method import learncounts
    here = Path(__file__).resolve().parents[1]
    assert learncounts.unrecorded(here) is None
    for f in (learncounts.untested_rules, learncounts.lessons_not_taken, learncounts.seen_again):
        assert f(here) >= 0


def test_the_keeper_rule_says_a_fallen_floor_once(tmp_path):
    root = project(tmp_path, FLOORS, live=70)
    sent, st = [], {}
    p = SimpleNamespace(repo=str(root))
    pg.rule_goals(p, {}, st, {"now": NOW}, send=sent.append)
    (root / "state" / "n.json").write_text(json.dumps({"v": 90}))
    first = pg.rule_goals(p, {}, st, {"now": NOW + 2 * 3600}, send=sent.append)
    (root / "state" / "n.json").write_text(json.dumps({"v": 90}))
    again = pg.rule_goals(p, {}, st, {"now": NOW + 4 * 3600}, send=sent.append)
    assert len(sent) == 1 and sent[0].startswith("GOAL FLOOR: ") and first and not again


def test_fieldkit_states_its_own_goal_and_the_four_floors():
    root = Path(__file__).resolve().parents[1]
    pid, g = pg.goals_of(root)
    assert pid == "fieldkit" and g["project"]["unit"] == "merges a day"
    assert len(g["floors"]) == 4 and any(f["id"] == "learn-rules-without-test" for f in g["floors"])


def test_the_prompt_hook_carries_the_goal_line(tmp_path, monkeypatch):
    from fieldkit.autopilot import room
    root = project(tmp_path, PAGES, live=12)
    pg.tick(root)                                                          # now: the cache must be young
    call = {"cwd": str(root), "session_id": "hook-s"}
    got = room._goal(call, "SessionStart")
    assert got.splitlines()[0] == "GOAL: ship the manual. Today: 12 of 40 pages a week."
    monkeypatch.setattr(pg, "hook_lines", lambda *a, **k: ("X", ""))
    assert room._goal(call, "PreToolUse") == ""                            # only at a start or a prompt
    assert room._goal(call, "SessionStart") == "X"
    assert room._goal({"cwd": str(root)}, "SessionStart") == ""            # no session, no line
    monkeypatch.undo()
    assert "GOAL: ship the manual" in room._context({"cwd": str(root), "session_id": "ctx-s"}, "SessionStart")


def test_the_keeper_runs_the_goals_rule_and_the_verb_shows_the_goal(tmp_path, monkeypatch, capsys):
    from fieldkit import cli
    from fieldkit.lifecycle import keeper
    root = project(tmp_path, PAGES, live=12)
    assert keeper.RULES["goals"] is keeper.rule_goals
    assert keeper.rule_goals(SimpleNamespace(repo=str(root)), {}, {}, {"now": NOW}) == []
    assert live_of(root)["line"].startswith("GOAL:")
    monkeypatch.chdir(root)
    assert cli.main(["goals", "show"]) == 0
    assert "project: ship the manual" in capsys.readouterr().out
