"""G17.102: a proof plan row that no longer matches its code is found, by text alone.

2026-12-23: 266 of 3,548 rows of tests/*mutations*.yaml on main named text that was no longer in the code. A dead row
proves nothing and says nothing; nothing read a plan after its first run. `fieldkit mutate --check-plans` reads them
with the proof tool's own rule (the text occurs exactly `count` times), and the push gate refuses a branch that kills
a row, with the row named. Judged by the branch's own diff: a row another change killed is not this branch's red."""
import subprocess
from pathlib import Path

import pytest
import yaml

from fieldkit.autopilot import toolrouter
from fieldkit.method import mutate

ROOT = Path(__file__).resolve().parents[1]
CODE = "def rule(x):\n    if x > 3:\n        return True\n    return False\n"
PLAN = ("- file: code.py\n  swap: ['if x > 3:', 'if x > 99:']\n  why: the limit\n"
        "- file: code.py\n  swap: ['return False', 'return True']\n  why: the answer\n")
NAME = "tests/code_mutations.yaml"


def git(root, *a):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=str(root),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def put(root, rel, text):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(text.encode("utf-8"))


def tree(root, code=CODE, plan=PLAN):
    put(root, "code.py", code)
    put(root, NAME, plan)
    return root


def repo(root, code=CODE, plan=PLAN):
    """main holds the code and its plan; the work goes on in branch fix/x; origin/main is main."""
    git(root, "init", "-q", "-b", "main")
    tree(root, code, plan)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "main")
    git(root, "update-ref", "refs/remotes/origin/main", "main")
    git(root, "switch", "-qc", "fix/x")
    return root


def commit(root, msg="work"):
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)


def test_a_row_can_run_only_when_its_text_is_there_exactly_as_often_as_it_says():
    assert mutate.row_refusal("a", 1, "xax") == ""
    assert "occurs 0 time(s), expected 1" in mutate.row_refusal("a", 1, "xx")
    assert "occurs 2 time(s), expected 1" in mutate.row_refusal("a", 1, "aa")        # which one? never guessed
    assert mutate.row_refusal("a", 2, "aa") == ""
    assert "gone" in mutate.row_refusal("a", 1, None)


def test_a_quoted_text_that_lost_its_line_breaks_is_named_as_that():
    """The first dead row found (tests/job_truth_mutations.yaml): a single-quoted YAML text over two lines."""
    plan = "- file: code.py\n  swap:\n  - '    if x > 3:\n        return True'\n  - '    if x > 3:\n        return 0'\n"
    (_, f, old, count), = mutate.plan_rows(plan)
    assert "\n" not in old                                   # YAML folded the line break to a space
    why = mutate.row_refusal(old, count, CODE)
    assert "occurs 0 time(s)" in why and "line breaks" in why
    assert "line breaks" not in mutate.row_refusal("nowhere", 1, CODE)


def test_every_dead_row_of_a_tree_is_found_and_counted(tmp_path):
    tree(tmp_path)
    assert mutate.scan_plans(tmp_path) == ([], 2, 1)
    put(tmp_path, "code.py", CODE.replace("x > 3", "x > 4"))
    dead, rows, plans = mutate.scan_plans(tmp_path)
    assert [(d["plan"], d["row"], d["file"]) for d in dead] == [(NAME, 1, "code.py")] and (rows, plans) == (2, 1)
    (tmp_path / "code.py").unlink()
    assert [d["row"] for d in mutate.scan_plans(tmp_path)[0]] == [1, 2]


def test_a_plan_the_tool_cannot_read_is_a_finding_not_a_crash(tmp_path):
    tree(tmp_path, plan="mutations:\n  - file: code.py\n")
    dead, rows, plans = mutate.scan_plans(tmp_path)
    assert [(d["plan"], d["row"]) for d in dead] == [(NAME, 0)] and rows == 0
    tree(tmp_path, plan="- file: [code.py\n")
    assert [(d["plan"], d["row"]) for d in mutate.scan_plans(tmp_path)[0]] == [(NAME, 0)]


def test_a_branch_reads_only_the_plans_it_touches(tmp_path):
    tree(tmp_path, code="nothing\n")                          # both rows dead, the branch touched neither file
    put(tmp_path, "other.py", "y = 1\n")
    put(tmp_path, "tests/other_mutations.yaml", "- file: other.py\n  swap: ['y = 2', 'y = 3']\n")
    dead, rows, plans = mutate.scan_plans(tmp_path, {"other.py"})
    assert [(d["plan"], d["row"]) for d in dead] == [("tests/other_mutations.yaml", 1)] and (rows, plans) == (1, 1)
    assert mutate.scan_plans(tmp_path, {"README.md"}) == ([], 0, 0)


def test_a_branch_that_kills_a_row_is_told_which_before_and_after_the_commit(tmp_path):
    repo(tmp_path)
    assert mutate.newly_dead("origin/main", tmp_path) == []
    put(tmp_path, "code.py", CODE.replace("x > 3", "x > 4"))
    seen = mutate.newly_dead("origin/main", tmp_path)        # not committed yet: found before the commit, too
    assert [(d["plan"], d["row"], d["was"]) for d in seen] == [(NAME, 1, "alive before this branch")]
    commit(tmp_path)
    assert [(d["plan"], d["row"], d["was"]) for d in mutate.newly_dead("origin/main", tmp_path)] == [
        (NAME, 1, "alive before this branch")]
    put(tmp_path, NAME, PLAN.replace("x > 3", "x > 4").replace("x > 99", "x > 98"))
    commit(tmp_path, "the row follows the code")
    assert mutate.newly_dead("origin/main", tmp_path) == []


def test_a_row_dead_before_the_branch_is_not_the_branchs_red(tmp_path):
    repo(tmp_path, code=CODE.replace("x > 3", "x > 4"))       # row 1 was dead on main already
    put(tmp_path, "code.py", CODE.replace("x > 3", "x > 4") + "# a comment\n")
    commit(tmp_path)
    assert [d["row"] for d in mutate.scan_plans(tmp_path)[0]] == [1]          # the whole tree still counts it
    assert mutate.newly_dead("origin/main", tmp_path) == []


def test_a_row_that_arrives_dead_is_found(tmp_path):
    repo(tmp_path)
    put(tmp_path, NAME, PLAN + "- file: code.py\n  swap: ['return Maybe', 'return True']\n  why: never there\n")
    put(tmp_path, "tests/new_mutations.yaml", "- file: code.py\n  swap: ['x > 7', 'x > 8']\n")
    commit(tmp_path)
    assert sorted((d["plan"], d["row"], d["was"]) for d in mutate.newly_dead("origin/main", tmp_path)) == [
        (NAME, 3, "new in this branch"), ("tests/new_mutations.yaml", 1, "new in this branch")]


def test_a_plan_the_branch_made_unreadable_is_found_and_one_unreadable_before_is_not(tmp_path):
    repo(tmp_path)
    put(tmp_path, NAME, "- file: [code.py\n")
    commit(tmp_path)
    assert [(d["row"], d["was"]) for d in mutate.newly_dead("origin/main", tmp_path)] == [
        (0, "readable before this branch")]
    other = tmp_path / "second"
    other.mkdir()
    repo(other, plan="- file: [code.py\n")
    put(other, NAME, "- file: [code.py\n# touched\n")
    commit(other)
    assert mutate.newly_dead("origin/main", other) == []


def test_without_a_merge_base_nothing_is_judged(tmp_path):
    repo(tmp_path)
    assert mutate.newly_dead("no/such-ref", tmp_path) is None


def test_the_push_gate_names_the_plan_the_row_and_the_fix(tmp_path):
    repo(tmp_path)
    assert mutate.plans_gate(tmp_path) is None
    put(tmp_path, "code.py", "nothing\n")
    commit(tmp_path)
    said = mutate.plans_gate(tmp_path)
    assert f"{NAME} row 1 (alive before this branch)" in said and "occurs 0 time(s)" in said and "code.py" in said
    assert "and 1 more" in said and "fieldkit mutate --plan" in said


def test_the_push_gate_is_in_the_table_and_always_runs():
    gates = yaml.safe_load((ROOT / "fieldkit/method/preflight.yaml").read_text(encoding="utf-8"))["gates"]
    mine, = [g for g in gates if g.get("fn") == "fieldkit.method.mutate:plans_gate"]
    assert "when" not in mine                                # a row dies when ANY file a plan names changes
    assert "fieldkit mutate --check-plans origin/main" in mine["fix"]


def test_the_command_counts_the_whole_tree_and_exits_3(tmp_path, capsys):
    repo(tmp_path)
    assert mutate.main(["--check-plans", "--root", str(tmp_path)]) == 0
    assert "proof rows: 0 of 2 row(s) can no longer run (0 of 1 plans)" in capsys.readouterr().out
    put(tmp_path, "code.py", CODE.replace("x > 3", "x > 4"))
    assert mutate.main(["--check-plans", "--root", str(tmp_path)]) == 3
    out = capsys.readouterr().out
    assert f"DEAD   1  {NAME}  rows 1" in out and "proof rows: 1 of 2 row(s) can no longer run (1 of 1 plans)" in out
    assert "NEXT: change the row's text" in out
    assert mutate.main(["--check-plans", "origin/main", "--root", str(tmp_path)]) == 3
    out = capsys.readouterr().out
    assert f"DEAD {NAME} row 1 (alive before this branch)" in out and "1 row(s) this branch killed" in out
    assert mutate.main(["--check-plans", "no/such-ref", "--root", str(tmp_path)]) == 0
    assert "nothing was judged" in capsys.readouterr().out


def test_a_long_list_shows_the_worst_plans_first_and_says_how_many_more(tmp_path, capsys):
    put(tmp_path, "code.py", "nothing\n")
    for i in range(mutate.SHOWN + 2):
        put(tmp_path, f"tests/p{i:02d}_mutations.yaml", "- file: code.py\n  swap: [a, b]\n" * (2 if i == 5 else 1))
    assert mutate.main(["--check-plans", "--root", str(tmp_path)]) == 3
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "DEAD   2  tests/p05_mutations.yaml  rows 1, 2"
    assert sum(line.startswith("DEAD") for line in out) == mutate.SHOWN and "... and 2 more plan(s): add --all" in out
    assert mutate.main(["--check-plans", "--all", "--root", str(tmp_path)]) == 3
    assert sum(line.startswith("DEAD") for line in capsys.readouterr().out.splitlines()) == mutate.SHOWN + 2


def test_the_text_check_is_not_heavy_and_hides_no_test_run():
    def heavy(cmd):
        return toolrouter.heavy_refusal(cmd, platform="win32") is not None

    for cmd in ("python -m fieldkit mutate --check-plans",
                "fieldkit mutate --check-plans --all",
                "cd X && PYTHONPATH=. python -m fieldkit mutate --check-plans origin/main | tail -5",
                "C:/tools/python.exe -m fieldkit mutate --check-plans"):
        assert not heavy(cmd), cmd
    for cmd in ("python -m fieldkit mutate --plan p.yaml -- python -m pytest -q tests/test_x.py",
                "python -m fieldkit mutate --check-plans; python -m fieldkit mutate --plan p.yaml -- pytest -q tests/test_x.py",
                "python -m fieldkit mutate --check-plans && python -m pytest tests",
                "python -m fieldkit mutate --check-plans $(python -m pytest tests)",
                "python -m fieldkit mutate --plan p.yaml --check-plans -- pytest tests/test_x.py"):
        assert heavy(cmd), cmd


def test_with_check_plans_first_the_tool_never_reaches_its_test_runner(tmp_path, monkeypatch):
    """What the router's exemption rests on: the word decides, whatever follows it."""
    tree(tmp_path)
    monkeypatch.setattr(mutate, "mutate", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a test run started")))
    monkeypatch.setattr(mutate, "run_test", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a test run started")))
    assert mutate.main(["--check-plans", "--root", str(tmp_path)]) == 0
    with pytest.raises(SystemExit) as e:                      # argparse refuses the words it does not know
        mutate.main(["--check-plans", "--root", str(tmp_path), "--", "python", "-m", "pytest"])
    assert e.value.code == 2


def test_the_plans_this_change_wrote_or_revived_can_run():
    mine = {"tests/proof_rows_match_mutations.yaml", "tests/job_truth_mutations.yaml"}
    dead, rows, plans = mutate.scan_plans(ROOT, mine)
    assert plans == 2 and rows >= 10 and dead == []
