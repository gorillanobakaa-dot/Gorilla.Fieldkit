"""fieldkit plan next (2026-10-28): the Order table's current phase, the items merged pull requests finished, and the
one line zero, the handovers and the room hook carry."""
import json
import subprocess

import pytest

from fieldkit import plan

PLAN_MD = """# plan

| id | what | status |
|---|---|---|
| R1 | brake | PLANNED |
| R2 | rules | WINDOWS DONE (PR #150). Left: Linux |
| O2 | room | PLANNED |
| O4 | waits | PLANNED |
| C6 | hooks | PARTIAL (PR #162: no cursor rewrite) |
| L4 | kept | DONE (exists) |

## Order (approved)

| phase | items | why first |
|---|---|---|
| 1. Brakes | R1 + L4 | money |
| 2. Lighter | R2 + O2, O4 | every call |
| 3. Household | C6 | firepower |
| 4. One system | W10 | last |

## Owner decisions

- R9 is not in the order.
"""


def git(root, *a):
    subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "fk"
    (r / "docs").mkdir(parents=True)
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.org")
    git(r, "config", "user.name", "t")
    git(r, "commit", "-q", "--allow-empty", "-m", "old")
    git(r, "switch", "-q", "-c", "feat/old")
    git(r, "commit", "-q", "--allow-empty", "-m", "o")
    git(r, "switch", "-q", "main")
    git(r, "merge", "-q", "--no-ff", "feat/old", "-m", "Merge pull request #100 from x/feat/old\n\nstage (O4)")
    (r / "docs" / "HARNESS-PLAN.md").write_text(PLAN_MD, encoding="utf-8")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "plan")
    return r


def merge(r, n, title, branch):
    git(r, "switch", "-q", "-c", branch)
    git(r, "commit", "-q", "--allow-empty", "-m", "w")
    git(r, "switch", "-q", "main")
    git(r, "merge", "-q", "--no-ff", branch, "-m", f"Merge pull request #{n} from x/{branch}\n\n{title}")


def test_the_order_and_the_items_are_read_from_the_plan():
    assert plan.items(PLAN_MD) == {"R1": "PLANNED", "R2": "WINDOWS DONE (PR #150). Left: Linux", "O2": "PLANNED",
                                   "O4": "PLANNED", "C6": "PARTIAL (PR #162: no cursor rewrite)", "L4": "DONE (exists)"}
    assert plan.order(PLAN_MD) == [("1. Brakes", ["R1", "L4"]), ("2. Lighter", ["R2", "O2", "O4"]),
                                   ("3. Household", ["C6"]), ("4. One system", ["W10"])]


def test_merged_items_close_and_the_phase_moves_on(repo):
    r = plan.next_(repo)
    assert r["phase"] == "1. Brakes" and r["open"] == ["R1"] and r["done"] == ["L4"] and r["merged"] == {}    # #100 (O4) predates the plan
    merge(repo, 152, "rotate: stop (R1)", "feat/r1")
    merge(repo, 162, "room: only what changed (O2, C6)", "fix/o2")
    merge(repo, 170, "a fix that names R2 in passing", "fix/x")                      # not in the trailing parenthesis
    r = plan.next_(repo)
    assert r["merged"] == {"R1": "#152", "O2": "#162", "C6": "#162"}
    assert r["phase"] == "2. Lighter" and r["open"] == ["R2", "O4"] and r["done"] == ["O2"]
    assert r["line"].startswith("PLAN: phase 2. Lighter: open R2 O4 (done O2)")
    assert [p["open"] for p in r["phases"]][2:] == [["C6"], ["W10"]]                   # PARTIAL by hand wins


def test_write_marks_only_planned_cells_and_the_line_is_saved(repo, capsys):
    merge(repo, 152, "rotate: stop (R1)", "feat/r1")
    merge(repo, 150, "rules (R2)", "feat/r2")
    assert plan.main(["next", "--repo", str(repo), "--write"]) == 0
    text = (repo / "docs" / "HARNESS-PLAN.md").read_text(encoding="utf-8")
    assert "| R1 | brake | DONE (PR #152) |" in text
    assert "| R2 | rules | WINDOWS DONE (PR #150). Left: Linux |" in text                # not PLANNED: left as written
    assert "written DONE: R1" in capsys.readouterr().out
    saved = json.loads(plan.state_file().read_text(encoding="utf-8"))
    assert saved["phase"] == "2. Lighter" and plan.line(live=False) == saved["line"]


def test_no_plan_file_is_said_not_hidden(tmp_path, capsys):
    assert plan.main(["next", "--repo", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "fk master" in out and "HARNESS-PLAN" not in out and plan.line(tmp_path) == out.strip()
    assert plan.line(live=False) == ""                                                   # nothing saved yet


def test_the_room_hook_shows_the_saved_line_once_on_a_prompt(monkeypatch, tmp_path, capsys):
    import io
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    import inspect
    riders = [n for n, f in vars(room).items() if n.startswith("_") and n != "_plan" and inspect.isfunction(f)
              and list(inspect.signature(f).parameters) == ["call", "event", "ctx"]]
    assert {"_net", "_hog", "_rotate", "_ideas", "_refusals", "_primer", "_skills"} <= set(riders)
    for f in riders:      # every other rider is silent, also one added later (2026-12-22: the skill-list line of another
        monkeypatch.setattr(room, f, lambda call, event, ctx: ctx)      # test's home folder came first, on one CI machine)
    plan.state_file().write_text(json.dumps({"line": "PLAN: phase 3. X: open R2"}), encoding="utf-8")

    def hook(event):
        room.hook(io.StringIO(json.dumps({"session_id": "s", "hook_event_name": event, "tool_name": "Bash" if
                                          event == "PostToolUse" else None, "tool_input": {"command": "ls"}})))
        out = capsys.readouterr().out
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""
    assert hook("PostToolUse") == ""                                                     # tool calls: never
    assert hook("UserPromptSubmit") == "PLAN: phase 3. X: open R2"
    assert hook("UserPromptSubmit") == ""                                                # once
    plan.state_file().write_text(json.dumps({"line": "PLAN: phase 3. X: open R2 O4"}), encoding="utf-8")
    assert hook("UserPromptSubmit") == "PLAN: phase 3. X: open R2 O4"                    # the open items changed


def test_zero_status_prints_the_plan_line_first(monkeypatch, capsys):
    from fieldkit.zero import net
    monkeypatch.setattr(plan, "line", lambda *a, **k: "PLAN: phase 3. X: open R2")
    monkeypatch.setattr(net, "status", lambda: {"established": False, "net": {}, "level": 0})
    monkeypatch.setattr(net, "status_lines", lambda r: ["NET: none"])
    net.main(["status"])
    assert capsys.readouterr().out.splitlines()[:3] == ["PLAN: phase 3. X: open R2", "", "NET: none"]


def test_an_item_the_owner_holds_is_never_the_next_thing(tmp_path):
    # 2026-11-10: W rows were never read, so W10's "FINAL GOAL, not now" showed as "open W10" in every hook line
    r = tmp_path / "fk"
    (r / "docs").mkdir(parents=True)
    (r / "docs" / "HARNESS-PLAN.md").write_text(PLAN_MD.replace(
        "| L4 | kept | DONE (exists) |",
        "| L4 | kept | DONE (exists) |\n| W10 | one system | FINAL GOAL, not now: only when the owner says |\n"
        "| Z1 | watch | DONE (PR #9) |").replace("| 4. One system | W10 | last |", "| 4. One system | Z1, W10 | last |"
    ).replace("| PLANNED |", "| DONE |").replace("WINDOWS DONE (PR #150). Left: Linux", "DONE")
        .replace("PARTIAL (PR #162: no cursor rewrite)", "DONE"), encoding="utf-8")
    n = plan.next_(r, run=lambda *a, **k: subprocess.CompletedProcess(a, 1, "", ""))
    assert "open W10" not in n["line"] and "held by the owner" in n["line"] and "W10" in n["line"], n["line"]
    (r / "docs" / "HARNESS-PLAN.md").write_text(
        (r / "docs" / "HARNESS-PLAN.md").read_text().replace("| R1 | brake | DONE |", "| R1 | brake | PLANNED |"))
    n = plan.next_(r, run=lambda *a, **k: subprocess.CompletedProcess(a, 1, "", ""))
    assert n["open"] == ["R1"] and n["line"].startswith("PLAN: phase 1. Brakes: open R1") and "held by the owner: W10" in n["line"]


def test_plan_next_prints_a_held_row_as_held_never_done_or_open(tmp_path, capsys):
    r = tmp_path / "fk"
    (r / "docs").mkdir(parents=True)
    (r / "docs" / "HARNESS-PLAN.md").write_text(
        "| R1 | brake | PLANNED |\n| W10 | one system | FINAL GOAL, not now |\n\n## Order\n\n| phase | items | why |\n"
        "|---|---|---|\n| 1. Brakes | R1 | x |\n| 8. One system | W10 | last |\n", encoding="utf-8")
    plan.main(["next", "--repo", str(r)])
    out = capsys.readouterr().out
    assert "  held  8. One system: W10 (held by the owner, not work to do)" in out, out
    assert "done  8." not in out and "open W10" not in out and "NEXT: work on R1" in out


def test_a_pr_title_that_starts_with_the_row_id_counts_as_its_merge():
    # 2026-11-10: "P24: Zero as commander ..." (#415) was not seen; only a trailing "(P24)" counted
    assert plan.HEAD_IDS.match("P24: Zero as commander").group(1) == "P24"
    assert plan.HEAD_IDS.match("P4, P7: image pipeline").group(1) == "P4, P7"
    assert plan.HEAD_IDS.match("plan: W rows are read") is None


def test_next_reads_the_master_plan_not_the_history_file(tmp_path):
    """Owner test 1 (2026-12-19): `fk next` from the home folder said HARNESS-PLAN.md is missing."""
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (rows / "A1.md").write_text("---\nstate: DONE\n---\nfirst thing\n", encoding="utf-8")
    (rows / "A2.md").write_text("---\nstate: PLANNED\n---\nsecond thing to do\n", encoding="utf-8")
    r = plan.next_(tmp_path)
    assert r["ok"] and r["open"] == ["A2"]
    assert r["line"].startswith("MASTER PLAN: 1 left") and "A2: second thing to do" in r["line"]
    assert "HARNESS-PLAN" not in r["line"]


def test_a_row_that_opens_with_its_own_name_is_named_once_in_the_line(tmp_path):
    """G19.188: a row written by `fk gaps` starts with its 46-character name; the line said the name twice."""
    rows, name = tmp_path / "docs" / "plan" / "rows", "G1.4-task-some-long-name-2ba28d"
    rows.mkdir(parents=True)
    (rows / f"{name}.md").write_text(f"---\nstate: OPEN\n---\n{name}: this computer has a task\n", encoding="utf-8")
    line = plan.next_(tmp_path)["line"]
    assert line.count(name) == 1 and f"Next: {name}: this computer has a task" in line


def test_the_plan_line_rides_a_prompt_and_never_a_tool_call(monkeypatch):
    from fieldkit.autopilot import room
    monkeypatch.setattr(plan, "line", lambda live=False: "PLAN: phase 3")
    assert room._plan({}, "PostToolUse", "before") == "before"
    assert room._plan({}, "UserPromptSubmit", "before") == "before\nPLAN: phase 3"


def test_g19_512_master_line_explains_zero_dropped(tmp_path):
    from fieldkit import masterplan
    line = masterplan.left_line(earlier=True)
    if " 0 dropped," in line:
        assert "0 dropped:" in line and "one moment" in line
    assert "0 dropped:" not in masterplan.left_line(earlier=False)


def test_g19_512_sitrep_empty_lines_say_one_moment():
    import yaml
    d = yaml.safe_load(open("fieldkit/sitrep/gather_phrases.yaml", encoding="utf8"))
    for lang in ("en", "ro", "de", "es", "it", "pt", "fr"):
        assert d[lang]["nothing"] != d["en"]["nothing"] or lang == "en"
        assert len(d[lang]["nothing"]) > 50 and len(d[lang]["hid_none"]) > 50
    assert "one moment" in d["en"]["nothing"] and "at this moment" in d["en"]["hid_none"]
