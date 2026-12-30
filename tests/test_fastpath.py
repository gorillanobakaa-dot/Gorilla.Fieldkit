"""The GitHub fast path, G3 and G4 (plan G11.44): what a pull request runs, who watches main, one file per plan row,
generated files built not committed."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

from fieldkit import plan_progress, planrows
from fieldkit.core import generated
from fieldkit.method import mainred

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.util.spec_from_file_location("ci_e2e", ROOT / ".github" / "ci_e2e.py")
e2e = importlib.util.module_from_spec(loader)
loader.loader.exec_module(e2e)


def test_a_pull_request_runs_only_the_e2e_whose_script_it_changes(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert e2e.select(["fieldkit/cli.py", "fieldkit/leakgate/gate.py"]) == {"e2e": [], "e2e_l15": []}
    assert e2e.select([".github/e2e/fast_path.py"])["e2e"] == ["e2e-fast-path-linux", "e2e-fast-path-windows"]


def test_a_pull_request_that_changes_a_rust_program_runs_its_e2e_on_both_systems(monkeypatch):
    monkeypatch.chdir(ROOT)
    got = e2e.select(["rust/gorilla-audit/src/relapse.rs"])
    assert got["e2e_l15"] == ["e2e-gorilla-audit-linux", "e2e-gorilla-audit-windows"], got
    assert e2e.select(["rust/no-such-program/src/x.rs", "rust/README.md"]) == {"e2e": [], "e2e_l15": []}


def test_a_change_of_a_python_reader_compares_it_with_its_rust_twin(monkeypatch):
    """2026-12-22: lifecycle/roundup.py changed alone, merged green, and main turned red."""
    monkeypatch.chdir(ROOT)
    both = ["e2e-gorilla-audit-linux", "e2e-gorilla-audit-windows"]
    got = e2e.select(["fieldkit/lifecycle/roundup.py"])["e2e_l15"]
    assert set(both) <= set(got), got
    assert "e2e-roundup-linux" in got, "the script that runs `fieldkit roundup` runs too (G19.174)"
    assert e2e.select(["fieldkit/lifecycle/roles.yaml"])["e2e_l15"] == both, "a settings file built into the program"
    assert all((ROOT / p).is_file() for p in e2e.twins())
    assert e2e.select(["docs/VISION.md"]) == {"e2e": [], "e2e_l15": []}


def test_main_runs_everything(monkeypatch, tmp_path):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    e2e.main("full")
    import json
    got = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
    alone = {wf: set(json.loads(got[wf])) for wf in e2e.WORKFLOWS}
    packed = {wf: {j.split("/", 1)[1] for row in json.loads(got["e2e_pack"]) for j in row["jobs"].split(",")
                   if j.startswith(wf + "/")} for wf in e2e.WORKFLOWS}
    for wf in e2e.WORKFLOWS:                               # everything = every job of the file, alone or in a pack, once
        assert alone[wf] | packed[wf] == set(e2e.workflow_jobs(wf)) and not alone[wf] & packed[wf]
    text = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    assert "merge-proof" not in text                       # a pull request's partial run is no proof for main
    assert "*) base=full ;;" in text and '"17 3 * * *"' in text


def run(sha, conclusion, status="completed"):
    return {"headSha": sha, "conclusion": conclusion, "status": status, "url": "u/" + sha}


def test_red_main_names_the_streak_and_ignores_cancelled_runs():
    r = mainred.judge([run("d", "", "in_progress"), run("c", "failure"), run("x", "cancelled"), run("b", "failure"),
                       run("a", "success")])
    assert (r["state"], r["first_red"], r["last_green"], r["pending"]) == ("red", "b", "a", True)
    assert mainred.judge([run("c", "success"), run("b", "failure")])["state"] == "green"
    assert mainred.judge([run("c", "cancelled")])["state"] == "unknown"


def test_one_fix_job_per_streak_and_one_more_after_a_day():
    red = {"state": "red", "first_red": "b" * 12, "last_green": "a" * 12}
    key = mainred.due(red, {}, 1000.0, 24)
    assert key
    assert mainred.due(red, {key: 1000.0}, 1000.0 + 3600, 24) == ""
    assert mainred.due(red, {key: 1000.0}, 1000.0 + 25 * 3600, 24) == key
    assert mainred.due(dict(red, state="green"), {}, 1000.0, 24) == ""


def test_the_keeper_rule_starts_a_job_that_names_the_merges(monkeypatch, tmp_path):
    from fieldkit.lifecycle import keeper
    monkeypatch.setattr(keeper, "_brief_dir", lambda: tmp_path)
    started = []

    class P:
        def main_state(self):
            return {"state": "red", "pending": False, "first_red": "b" * 40, "last_green": "a" * 40, "url": "u",
                    "merges": [{"pr": 77, "sha": "bbbbbbbb"}]}

        def start(self, brief, **kw):
            started.append((Path(brief).read_text(encoding="utf-8"), kw))
            return {"id": "T1", "status": "started"}

    st, ctx = {}, {"now": 1000.0, "own": {}, "retry": []}
    acts = keeper.RULES["main_red"](P(), {"plan": "G11.44", "model": "sonnet"}, st, ctx)
    assert len(acts) == 1 and "#77" in started[0][0] and "fix/main-bbbbbbbb" in started[0][0]
    assert started[0][1] == {"again": True, "model": "sonnet"}
    assert keeper.RULES["main_red"](P(), {}, st, ctx) == []           # the same red: no second job
    assert st["main"]["state"] == "red"


TABLE = "# P\n\n| Step | What | State |\n|---|---|---|\n| G1.1 | old | OPEN |\n"


def test_a_row_file_wins_over_the_table_and_a_new_row_is_added(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / planrows.DEFAULT).write_text(TABLE, encoding="utf-8")
    planrows.put("G1.1", state="DONE (PR #1)", root=tmp_path)
    planrows.put("G1.2", text="new | thing", state="OPEN", root=tmp_path)
    assert plan_progress.rows(planrows.plan_text(planrows.DEFAULT, tmp_path)) == {"G1.1": "DONE (PR #1)", "G1.2": "OPEN"}
    assert "G1.2" not in planrows.overlay(TABLE, "docs/HARNESS-PLAN.md", planrows.load(tmp_path))
    with pytest.raises(planrows.RowError):
        planrows.path_of("../x", tmp_path)


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=test", *args],
                   check=True, capture_output=True)


def repo_with_plan(tmp_path, folder_first):
    (tmp_path / "docs").mkdir()
    (tmp_path / planrows.DEFAULT).write_text(TABLE, encoding="utf-8")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "plan")
    mark = tmp_path / planrows.MARK
    mark.parent.mkdir(parents=True)
    mark.write_text("rows", encoding="utf-8")
    if folder_first:
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-qm", "folder")
    git(tmp_path, "checkout", "-qb", "feat/x")
    (tmp_path / planrows.DEFAULT).write_text(TABLE.replace("OPEN", "DONE") + "| G1.9 | more | OPEN |\n", encoding="utf-8")
    git(tmp_path, "add", planrows.DEFAULT)
    git(tmp_path, "commit", "-qm", "edit the table")


def test_a_new_branch_that_edits_the_table_is_told_and_move_fixes_it(tmp_path):
    repo_with_plan(tmp_path, folder_first=True)
    rc, lines = planrows.check("main", tmp_path)
    assert rc == 3 and "plan rows --move main" in lines[-1]
    planrows.move("main", tmp_path)
    assert (tmp_path / planrows.DEFAULT).read_text(encoding="utf-8") == TABLE
    assert planrows.check("main", tmp_path)[0] == 0
    assert planrows.load(tmp_path)["G1.9"]["text"] == "more"
    assert planrows.load(tmp_path)["G1.1"]["state"] == "DONE"


def test_a_branch_older_than_the_folder_is_never_turned_red(tmp_path):
    repo_with_plan(tmp_path, folder_first=False)
    assert planrows.check("main", tmp_path)[0] == 0


def test_progress_counts_row_files_from_history(tmp_path):
    repo_with_plan(tmp_path, folder_first=True)
    planrows.put("G2.1", text="x", state="DONE", root=tmp_path)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "row")
    assert plan_progress.history(tmp_path)[-1][2]["G2.1"] == "DONE"


def test_no_generated_file_is_committed_and_heal_takes_one_out(tmp_path):
    assert generated.tracked(ROOT) == []
    git(tmp_path, "init", "-q")
    for rel in generated.FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("old", encoding="utf-8")
    git(tmp_path, "add", "-A")
    assert generated.tracked(tmp_path)
    assert sorted(generated.heal(tmp_path)) == sorted(generated.FILES)
    assert generated.tracked(tmp_path) == []


def test_a_missing_generated_file_is_built_once(tmp_path, monkeypatch):
    monkeypatch.delenv(generated.BUSY, raising=False)
    calls = []

    class R:
        returncode, stdout, stderr = 0, "", ""

    assert generated.ensure(run=lambda *a, **k: calls.append(a) or R(), root=tmp_path) is True
    assert generated.ensure(run=lambda *a, **k: calls.append(a) or R(), root=ROOT) is False
    assert len(calls) == 1


def test_a_pull_or_branch_switch_rebuilds_the_generated_files(monkeypatch):
    hook = (ROOT / "hooks" / "post-merge").read_text(encoding="utf-8")
    lines = [line.strip() for line in hook.splitlines() if not line.lstrip().startswith("#")]
    assert any('"$c" -m fieldkit.core.aftermerge ' in line for line in lines)
    from fieldkit.core import aftermerge, generated
    asked = []
    monkeypatch.setattr(generated, "main", lambda argv: asked.append(argv) or 0)
    monkeypatch.setenv(aftermerge.LATER, "1")
    assert aftermerge.main() == 0 and asked == [["build"]]


def test_a_build_lets_no_child_text_reach_the_terminal(tmp_path, monkeypatch, capfd):
    from fieldkit import aliases
    from fieldkit.core import cmdtree, generated, platform_gate

    def noisy(*_):
        os.write(1, b"HELP-LEAK")
        os.write(2, b"HELP-LEAK")
        return "x"

    monkeypatch.setattr(generated, "ROOT", tmp_path)
    monkeypatch.setattr(cmdtree, "generate", noisy)
    monkeypatch.setattr(cmdtree, "render", lambda tree: tree)
    monkeypatch.setattr(aliases, "generated_text", noisy)
    monkeypatch.setattr(platform_gate, "build_index", lambda tools: {})
    monkeypatch.setattr(platform_gate, "public_tools", lambda: [])
    assert len(generated.build_here()) == 3
    seen = capfd.readouterr()
    assert "HELP-LEAK" not in seen.out + seen.err


def test_a_first_build_prints_no_notice_into_a_pipe(tmp_path, capfd):
    """A fresh clone: a command's combined output must stay pure JSON (e2e readers parse stdout+stderr)."""
    from fieldkit.core import generated

    class R:
        returncode, stdout, stderr = 0, "", ""

    assert generated.ensure(run=lambda *a, **k: R(), root=tmp_path) is True
    out = capfd.readouterr()
    assert "building the generated files" not in out.out + out.err

def test_every_keeper_rule_names_a_plan_row_so_its_job_can_start():
    import yaml

    from fieldkit.lifecycle import brieflint
    rules = yaml.safe_load((ROOT / "fieldkit/lifecycle/keeper.yaml").read_text(encoding="utf-8"))["rules"]
    ids, _ = brieflint.plan_ids(ROOT)
    bad = {name: r["plan"] for name, r in rules.items() if r.get("plan") and r["plan"] not in ids}
    assert ids and not bad
    red = {"state": "red", "pending": False, "first_red": "b" * 40, "last_green": "a" * 40, "url": "u",
           "merges": [{"pr": 77, "sha": "bbbbbbbb"}]}
    text = mainred.brief(red, rules["main_red"]["plan"])
    assert [m for level, m in brieflint.lint(text, ROOT) if level == "refuse"] == []


def test_a_refused_fix_job_is_tried_again_on_the_next_pass(monkeypatch, tmp_path):
    from fieldkit.lifecycle import keeper
    monkeypatch.setattr(keeper, "_brief_dir", lambda: tmp_path)

    class P:
        def main_state(self):
            return {"state": "red", "pending": False, "first_red": "b" * 40, "last_green": "a" * 40, "url": "u",
                    "merges": []}

        def start(self, brief, **kw):
            raise ValueError("refused")

    st = {}
    for now in (1000.0, 1300.0):
        acts = keeper.RULES["main_red"](P(), {}, st, {"now": now, "own": {}, "retry": []})
        assert [a["ok"] for a in acts] == [False]
    assert list(keeper.RULES).index("main_red") < list(keeper.RULES).index("queue_start")   # a free slot goes to red main first

def test_red_main_names_the_commit_range_of_the_batch():
    text = "\n".join(mainred.describe({"state": "red", "first_red": "b" * 40, "last_green": "a" * 40, "url": "u",
                                       "merges": [{"pr": 1, "sha": "c"}, {"pr": 2, "sha": "d"}]}))
    assert "batch: commits aaaaaaaa..bbbbbbbb, 2 merge(s)" in text


def test_a_red_batch_is_halved_until_one_culprit_is_left():
    ms = [{"pr": n, "sha": f"s{n}", "full": f"s{n}"} for n in range(1, 9)]
    assert mainred.bisect([], {}) == {}
    assert mainred.bisect(ms, {})["test"] == 4                      # nothing known: test the middle
    assert mainred.bisect(ms, {"s4": "green"})["test"] == 6          # green in the middle: culprit is later
    assert mainred.bisect(ms, {"s4": "green", "s6": "red"})["test"] == 5
    assert mainred.bisect(ms, {"s4": "green", "s5": "green", "s6": "red"}) == {"culprit": 6, "sha": "s6"}
    assert mainred.bisect(ms, {"s2": "red"})["test"] == 1
    assert mainred.bisect(ms[:1], {}) == {"culprit": 1, "sha": "s1"}
    text = "\n".join(mainred.describe({"state": "red", "first_red": "b" * 40, "last_green": "a" * 40, "url": "u",
                                       "merges": ms[:2], "bisect": {"culprit": 2, "sha": "s2" * 4}}))
    assert "culprit: #2" in text and "only this one goes back" in text


def test_a_dead_fix_job_is_replaced_at_once_while_main_stays_red():
    """2026-12-15: the one fix job of a red streak died at 16:30 and the rule waited 24 h; main stayed red 10 h."""
    red = {"state": "red", "first_red": "b" * 12, "last_green": "a" * 12}
    key = "mainred:" + "a" * 12
    running = {key: {"at": 1000.0, "job": "T-1", "n": 1}}
    assert mainred.due(red, running, 1060.0, 24, {"T-1": {"status": "started"}}) == ""
    for ended in ("failed", "died", "blocked", "stopped"):
        assert mainred.due(red, running, 1060.0, 24, {"T-1": {"status": ended}}) == key, ended
    assert mainred.due(red, running, 1060.0, 24, {"T-1": {"status": "done"}}) == key          # done without a PR
    assert mainred.due(red, running, 1060.0, 24, {"T-1": {"status": "done", "pr": "u/1"}}) == ""  # its fix is in the train
    # G14.47: 25 h later the job still runs: no second fix job for the clock alone
    assert mainred.due(red, running, 1000.0 + 25 * 3600, 24, {"T-1": {"status": "started"}}) == ""
    assert mainred.due(red, running, 1000.0 + 25 * 3600, 24, {"T-1": {"status": "waiting-auth"}}) == ""
    assert mainred.due(red, running, 1000.0 + 25 * 3600, 24, {}) == key                       # no proof it runs: the clock
    # G19.76: a job whose fix waits in the train is not replaced by the clock; no streak goes past max_jobs by the clock
    assert mainred.due(red, running, 1000.0 + 25 * 3600, 24, {"T-1": {"status": "done", "pr": "u/1"}}) == ""
    assert mainred.due(red, {key: {"at": 1000.0, "n": 3}}, 1000.0 + 25 * 3600, 24, {}) == ""
    third = {key: {"at": 1000.0, "job": "T-1", "n": 3}}
    assert mainred.due(red, third, 1060.0, 24, {"T-1": {"status": "died"}}) == ""             # max_jobs_per_streak


def test_a_new_red_streak_is_re_run_once_before_a_fix_job():
    runs = [{"status": "completed", "conclusion": "failure", "headSha": "c" * 40, "attempt": 1,
             "url": "https://github.com/o/n/actions/runs/77"},
            {"status": "completed", "conclusion": "success", "headSha": "b" * 40}]
    r = mainred.judge(runs)
    assert mainred.rerun_due(r, {}) == "77"
    assert mainred.rerun_due(r, {"rerun:77": 1.0}) == ""
    waiting = [{"status": "queued", "conclusion": "", "headSha": "d" * 40}, *runs]
    assert mainred.rerun_due(mainred.judge(waiting), {}) == ""      # a re-run would push the newest commit's run out
    runs[0]["attempt"] = 2
    assert mainred.rerun_due(mainred.judge(runs), {}) == ""                                  # re-run already: red stands


def test_a_change_of_a_python_file_runs_the_e2e_scripts_that_import_it(monkeypatch):
    """2026-12-13, 12-19, 12-22: a change of autopilot/inbox.py merged green and the inbox e2e script turned main red."""
    monkeypatch.chdir(ROOT)
    assert ".github/e2e/mandate_inbox.py" in e2e.readers()["fieldkit/autopilot/inbox.py"]
    got = e2e.select(["fieldkit/autopilot/inbox.py"])
    want = e2e.select([".github/e2e/mandate_inbox.py"])
    assert any(want.values()) and all(set(want[w]) <= set(got[w]) for w in want), (got, want)
    assert e2e.select(["fieldkit/cli.py"]) == {"e2e": [], "e2e_l15": []}, "a file no script imports selects nothing"


def test_the_import_lines_of_a_script_are_read_in_every_shape(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for f in ("fieldkit/__init__.py", "fieldkit/one.py", "fieldkit/pack/__init__.py", "fieldkit/pack/two.py",
              "fieldkit/pack/three.py", "fieldkit/deep/four.py"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("", encoding="utf-8")
    scripts = tmp_path / ".github" / "e2e"
    scripts.mkdir(parents=True)
    (scripts / "a.py").write_text("from fieldkit import one, missing\nfrom fieldkit.pack import (two,\n    three as t)\n"
                                  "import fieldkit.deep.four\n", encoding="utf-8")
    (scripts / "b.py").write_text('run("python", "-c", "from fieldkit.pack import two; two.go()")\n'
                                  "from fieldkit.pack.two import go\n", encoding="utf-8")
    a, b = ".github/e2e/a.py", ".github/e2e/b.py"
    assert e2e.readers() == {"fieldkit/one.py": {a}, "fieldkit/__init__.py": {a}, "fieldkit/pack/two.py": {a, b},
                             "fieldkit/pack/three.py": {a}, "fieldkit/deep/four.py": {a}}


def test_g18_5_a_script_that_runs_a_verb_is_selected_by_the_verbs_file(tmp_path, monkeypatch):
    """A script that only runs `fieldkit VERB` imports no file; the verb's file (named by cli.py's dispatch) selects it."""
    (tmp_path / "fieldkit" / "lifecycle").mkdir(parents=True)
    (tmp_path / "fieldkit" / "lifecycle" / "permanence.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "fieldkit" / "cli.py").write_text(
        'def main(args):\n    if args[:1] == ["permanence"]:      # a verb\n        from .lifecycle import permanence\n'
        '        return permanence.main(args[1:])\n', encoding="utf-8")
    (tmp_path / ".github" / "e2e").mkdir(parents=True)
    (tmp_path / ".github" / "e2e" / "uses_verb.py").write_text('run(["python", "-m", "fieldkit", "permanence", "check"])\n'
                                                                'run("fieldkit permanence check")\n', encoding="utf-8")
    (tmp_path / ".github" / "e2e" / "other.py").write_text('run("fieldkit sync")\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert e2e.verb_files() == {"permanence": "fieldkit/lifecycle/permanence.py"}
    assert e2e.verb_readers() == {"fieldkit/lifecycle/permanence.py": {".github/e2e/uses_verb.py"}}


def test_every_shape_of_a_dispatch_line_ties_a_verb_to_its_file():
    """2026-12-23: a change of fieldkit/tokens/trim.py merged green and .github/e2e/trim.py turned main red, because the
    dispatch line that names five verbs at once was not read. The real cli.py: one verb of each shape."""
    files = e2e.verb_files()
    assert files["trim"] == "fieldkit/tokens/trim.py"                          # several verbs, module by the verb's name
    assert files["token-audit"] == "fieldkit/tokens/token_audit.py"
    assert files["gaps"] == "fieldkit/gaps/__init__.py"                                 # from . import gaps
    assert files["task"] == "fieldkit/lifecycle/__init__.py"                   # several verbs, one package
    assert "e2e-trim-linux" in e2e.select(["fieldkit/tokens/trim.py"])["e2e"]


def test_a_changed_settings_file_runs_the_e2e_scripts_that_name_it(monkeypatch):
    """2026-12-23: fieldkit/lifecycle/profiles.yaml moved to a new model and merged green; .github/e2e/jobmodel.py,
    which only main ran, named the old model: main red, and the next merge batch red with it."""
    monkeypatch.chdir(ROOT)
    got = e2e.select(["fieldkit/lifecycle/profiles.yaml"])
    want = e2e.select([".github/e2e/jobmodel.py"])
    assert any(want.values()) and all(set(want[w]) <= set(got[w]) for w in want), (got, want)
    assert e2e.select(["fieldkit/desk/nobody-names-this.yaml"]) == {"e2e": [], "e2e_l15": []}
    text = (ROOT / ".github/e2e/jobmodel.py").read_text(encoding="utf-8")
    assert "claude-opus-5" not in text and "claude-sonnet-5" not in text, "the script reads the names from the table"


def test_a_fix_job_that_still_runs_is_never_doubled_by_the_clock():
    from fieldkit.method import mainred
    rec, day = {"at": 0, "n": 1, "job": "T-1"}, 25 * 3600
    assert mainred._again(rec, day, 24, {"T-1": {"status": "started"}}, 3) is False
    assert mainred._again(rec, day, 24, {"T-1": {"status": "done", "pr": "u"}}, 3) is False     # its fix is in the train
    assert mainred._again(rec, day, 24, {}, 3) is True                                          # a job nobody knows: the clock


def test_g19_174_a_script_that_runs_a_verb_as_a_list_is_selected_by_the_verbs_file(tmp_path, monkeypatch):
    """2026-12-26: fast_path.py ran `[*fk, "plan", "row"]`; a change of fieldkit/plan.py selected nothing and main turned red."""
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "fieldkit" / "plan.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "fieldkit" / "cli.py").write_text(
        'def main(args):\n    if args[:1] == ["plan"]:      # a verb\n        from . import plan\n'
        '        return plan.main(args[1:])\n', encoding="utf-8")
    (tmp_path / ".github" / "e2e").mkdir(parents=True)
    (tmp_path / ".github" / "e2e" / "uses_list.py").write_text('run([*fk, "plan", "rows"], clone)\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert e2e.verb_files() == {"plan": "fieldkit/plan.py"}, "the case is there: the verb has a file"
    assert e2e.verb_readers() == {"fieldkit/plan.py": {".github/e2e/uses_list.py"}}


def test_g19_174_the_real_fast_path_script_is_selected_by_the_plan_file(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert ".github/e2e/fast_path.py" in e2e.verb_readers()["fieldkit/plan.py"]


def test_g19_174_main_red_names_every_failed_job_of_the_newest_red_run():
    runs = [{"headSha": "a" * 40, "conclusion": "failure", "event": "push", "databaseId": 7}]

    class GH:
        slug = "o/r"

        def __init__(self, data):
            self.data = data

        def _json(self, *a):
            assert a[:2] == ("run", "view") and a[2] == "7"
            return self.data

    jobs = {"jobs": [{"name": "windows-test-history-1", "conclusion": "failure"}, {"name": "ok", "conclusion": "success"},
                     {"name": "linux-test-history-1", "conclusion": "failure"}]}
    assert mainred.failed_jobs_of(GH(jobs), runs, "a" * 40) == ["linux-test-history-1", "windows-test-history-1"]
    assert mainred.failed_jobs_of(GH(None), runs, "a" * 40) is None, "GitHub did not answer: not an empty list"
    assert mainred.failed_jobs_of(GH(jobs), runs, "c" * 40) is None, "no run found: nobody checked, so not 'no failed job'"
    r = {"state": "red", "pending": False, "first_red": "a" * 40, "last_green": "b" * 40, "url": "u", "merges": [],
         "failed_jobs": ["linux-test-history-1", "windows-test-history-1"]}
    assert "windows-test-history-1" in "\n".join(mainred.describe(r))
    r["failed_jobs"] = None
    assert "NOT CHECKED" in "\n".join(mainred.describe(r))


def _package(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def test_g19_174_a_verb_is_tied_to_each_file_its_words_are_handed_to(tmp_path, monkeypatch):
    """planrows.py holds the row folder and answers `plan row`, but only plan.py was tied to the verb."""
    _package(tmp_path, {
        "fieldkit/cli.py": 'def main(args):\n    if args[:1] == ["plan"]:\n        from . import plan\n        return plan.main(args[1:])\n',
        "fieldkit/plan.py": "from . import rows, plumbing\nplumbing.run()\ndef main(argv):\n    return rows.cli(argv)\n",
        "fieldkit/rows.py": "def cli(argv):\n    from .closing import main as close\n    return close(argv)\n",
        "fieldkit/closing.py": "def main(argv):\n    return 0\n", "fieldkit/plumbing.py": "def run():\n    pass\n",
        ".github/e2e/one.py": 'run([sys.executable, "-m", "fieldkit", "plan", "row"])\n'})
    monkeypatch.chdir(tmp_path)
    assert e2e.verb_readers() == {f"fieldkit/{n}.py": {".github/e2e/one.py"} for n in ("plan", "rows", "closing")}, \
        "a file that is only used (plumbing.py) selects nothing: following every import costs far more"


def test_g19_174_a_verb_of_a_table_and_a_verb_with_a_parser_have_their_files(tmp_path, monkeypatch):
    _package(tmp_path, {
        "fieldkit/cli.py": 'METHODS = {"default-terminal": ("default_terminal", "text")}\n'
                           'LESSON_TOOLS = {"ff-x": ("fieldkit.firefox.x", "text")}\n'
                           "def _state(a):\n    from .reports import jobstate\n"
                           "def cmd_sitrep(a):\n    from . import sitrep\n    return _state(a)\n"
                           "def cmd_other(a):\n    from . import other\n"
                           "def build_parser():\n"
                           '    st = sub.add_parser("sitrep")\n    st.set_defaults(fn=cmd_sitrep)\n'
                           '    st = sub.add_parser("other")\n    st.set_defaults(fn=cmd_other)\n'
                           '    sub.add_parser("third").set_defaults(fn=cmd_other)\n',
        **{f"fieldkit/{n}.py": "" for n in ("method/default_terminal", "firefox/x", "reports/jobstate", "sitrep", "other")}})
    monkeypatch.chdir(tmp_path)
    assert e2e.verb_code() == {
        "default-terminal": {"fieldkit/method/default_terminal.py"}, "ff-x": {"fieldkit/firefox/x.py"},
        "sitrep": {"fieldkit/sitrep.py", "fieldkit/reports/jobstate.py"}, "other": {"fieldkit/other.py"},
        "third": {"fieldkit/other.py"}}
    assert set(e2e.verb_code({"other"})) == {"other"}


def test_g19_174_a_helper_that_passes_its_words_on_names_the_verb(tmp_path):
    script = tmp_path / "s.py"
    script.write_text('def fk(env, *args):\n    run([sys.executable, "-m", "fieldkit", *args], env)\n'
                      'def git(*args):\n    run(["git", *args])\n'
                      'fk({}, "plan", "master")\ngit("push")\n', encoding="utf-8")
    assert e2e.verbs_used(script) == {"plan"}


def test_g19_174_the_files_behind_plan_select_both_scripts_that_run_it(monkeypatch):
    monkeypatch.chdir(ROOT)
    want = {f"e2e-{s}-{o}" for s in ("fast-path", "one-master-plan") for o in ("linux", "windows")}
    monkeypatch.setattr(e2e, "readers", dict)                   # by the command alone, not by an import
    ties = e2e.verb_readers()
    monkeypatch.setattr(e2e, "verb_readers", lambda: ties)
    for name in ("plan", "planrows", "planclose", "plan_progress", "masterplan"):
        got = e2e.select([f"fieldkit/{name}.py"])
        assert want <= set(got["e2e"]) | set(got["e2e_l15"]), name
    for script, file in (("ship_preflight", "method/shippreflight"), ("sitrep_state", "reports/jobstate"),
                         ("lessons", "method/lessons"), ("powertoys", "method/powertoys"), ("mcp_remote", "method/mcp_remote"),
                         ("default_terminal", "method/default_terminal"), ("installer_test", "buildh/cli")):
        assert f".github/e2e/{script}.py" in ties.get(f"fieldkit/{file}.py", ()), script


def _red(sha, jobs):
    return {"state": "red", "pending": False, "first_red": "a" * 40, "newest_red": sha * 40, "last_green": "b" * 40,
            "url": "u", "merges": [], "failed_jobs": jobs}


def test_g19_174_zero_is_told_every_failed_job_once_per_red_run_also_while_a_fix_job_runs():
    jobs = [f"job-{i:02d}" for i in range(15)]
    seen = {"mainred:x": {"at": 0, "job": "T-1", "n": 1}}         # a fix job exists: it was silent then
    ctx = {"now": 100, "wake": []}
    mainred._said_red(_red("a", jobs), {}, seen, ctx)
    mainred._said_red(_red("a", jobs), {}, seen, ctx)
    assert len(ctx["wake"]) == 1, "said once for one run"
    assert all(j in ctx["wake"][0]["line"] for j in jobs), "none is cut off"
    mainred._said_red(_red("c", ["the-second-one"]), {}, seen, ctx)       # the next run of main, after the repair merged
    assert len(ctx["wake"]) == 2 and "the-second-one" in ctx["wake"][1]["line"]
    mainred._said_red(_red("d", None), {}, seen, ctx)
    mainred._said_red(_red("d", None), {}, seen, ctx)
    assert len(ctx["wake"]) == 3 and "NOT CHECKED" in ctx["wake"][2]["line"]
    mainred._said_red(_red("d", ["read-later"]), {}, seen, ctx)
    mainred._said_red(_red("d", None), {}, seen, ctx)
    assert len(ctx["wake"]) == 4 and "read-later" in ctx["wake"][3]["line"], "names once GitHub answers, then quiet"
    mainred._said_red(dict(_red("d", []), state="green"), {}, seen, ctx)
    assert not [k for k in seen if k.startswith("told:")], "a green main forgets the streak"


def test_g19_174_the_failed_jobs_are_read_when_no_green_run_is_known_and_when_github_refuses():
    class GH:
        slug, jobs = "o/r", {"jobs": [{"name": "x", "conclusion": "failure"}]}

        def _json(self, *a):
            if a[:2] == ("run", "list"):
                return [{"status": "completed", "conclusion": "failure", "headSha": "a" * 40, "event": "push", "databaseId": 7}]
            if self.jobs is None:
                raise RuntimeError("gh run view: 502")
            return self.jobs
    gh = GH()
    r = mainred.read(gh)
    assert not r["last_green"] and r["failed_jobs"] == ["x"]
    gh.jobs = None
    assert mainred.read(gh)["failed_jobs"] is None
    assert "names none" in "\n".join(mainred.describe(dict(r, failed_jobs=[])))


def test_a_change_of_a_git_hook_runs_the_e2e_that_reads_that_hook(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert ".github/e2e/one_master_plan.py" in e2e.hook_readers(["hooks/pre-commit"])
    assert e2e.hook_readers(["hooks/pre-commit"], have=[".github/e2e/one_master_plan.py"]).count(".github/e2e/one_master_plan.py") == 0
    assert e2e.hook_readers(["fieldkit/cli.py"]) == [] and e2e.hook_readers(["hooks/no-such-hook"]) == []
    got = e2e.select(["hooks/pre-commit"])["e2e"]
    assert "e2e-one-master-plan-linux" in got and "e2e-one-master-plan-windows" in got


def test_a_change_of_a_workflow_or_docs_page_runs_the_e2e_that_names_it(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".github/e2e").mkdir(parents=True)
    (tmp_path / ".github/e2e/reader.py").write_text('open("docs/PAGE.md")\n', encoding="utf-8")
    monkeypatch.setattr(e2e, "jobs_of", lambda name: {"j": "python .github/e2e/reader.py"})
    assert any(v == ["j"] for v in e2e.select(["docs/PAGE.md"]).values())
    assert not any(e2e.select(["docs/OTHER.md"]).values())


def test_g19_529_a_batch_red_on_mains_job_within_six_minutes_is_named():
    batches = [{"branch": "batch/a", "jobs": ["e2e-one-master-plan-linux", "other"], "at": 1200},
               {"branch": "batch/late", "jobs": ["e2e-one-master-plan-linux"], "at": 1000 + 7 * 60},
               {"branch": "batch/else", "jobs": ["other"], "at": 1000}]
    got = mainred.batch_same_job(["e2e-one-master-plan-linux"], 1000, batches)
    assert got == [("batch/a", ["e2e-one-master-plan-linux"])], "the job's name, only the near batch, only the shared job"
    wake = []
    r = {"newest_red": "a" * 40, "failed_jobs": ["e2e-one-master-plan-linux"], "red_at": 1000, "batch_runs": batches}
    seen = {}
    mainred._say_batches(r, seen, {"now": 5, "wake": wake})
    mainred._say_batches(r, seen, {"now": 6, "wake": wake})
    assert len(wake) == 1 and "e2e-one-master-plan-linux" in wake[0]["line"], "told once, with the job's name"
