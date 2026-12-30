"""G17.103: the proof plans run on GitHub, and a plan is run again only when its text, its code or its tests changed."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("ci_proofs", ROOT / ".github" / "ci_proofs.py")
proofs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(proofs)


def _repo(tmp_path, head="#   fieldkit mutate --plan tests/a_mutations.yaml -- python -m pytest -q -x tests/test_a.py -k \"one or two\"\n"):
    (tmp_path / "tests").mkdir()
    (tmp_path / "a.py").write_text("A = 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_a.py").write_text("def test_one(): pass\n", encoding="utf-8")
    (tmp_path / "tests" / "a_mutations.yaml").write_text(head + "- file: a.py\n  swap: ['1', '2']\n", encoding="utf-8")
    return tmp_path


def test_the_tests_of_a_plan_come_from_its_command_or_its_name(tmp_path):
    root = _repo(tmp_path)
    plan = root / "tests" / "a_mutations.yaml"
    assert proofs.tests_of(plan, root) == ["tests/test_a.py", "-k", "one or two"]
    plan.write_text("- file: a.py\n", encoding="utf-8")
    assert proofs.tests_of(plan, root) == ["tests/test_a.py"]
    (root / "tests" / "test_a.py").unlink()
    assert proofs.tests_of(plan, root) == []


def test_a_proven_plan_runs_again_only_when_something_it_depends_on_changed(tmp_path):
    root = _repo(tmp_path)
    known = {r["plan"]: r["key"] for r in proofs.pick({}, root)}
    assert len(known) == 1 and proofs.pick(known, root) == []
    for f in ("a.py", "tests/test_a.py", "tests/a_mutations.yaml"):
        p = root / f
        was = p.read_text(encoding="utf-8")
        p.write_text(was + "# more\n", encoding="utf-8")
        assert [r["plan"] for r in proofs.pick(known, root)] == ["tests/a_mutations.yaml"], f
        p.write_text(was, encoding="utf-8")


def test_a_plan_beside_the_code_it_breaks_runs_too_with_a_folder_of_tests(tmp_path):
    root = _repo(tmp_path)
    (root / "tests" / "pins").mkdir()
    (root / "tests" / "pins" / "test_p.py").write_text("def test_p(): pass\n", encoding="utf-8")
    (root / "kits" / "a").mkdir(parents=True)
    (root / "kits" / "a" / "mutations.yaml").write_text(
        "#  fieldkit mutate --plan kits/a/mutations.yaml -- python -m pytest -q -x tests/pins\n- file: a.py\n", encoding="utf-8")
    known = {r["plan"]: r for r in proofs.pick({}, root)}
    assert known["kits/a/mutations.yaml"]["tests"] == ["tests/pins", "tests/test_a.py"] and "tests/a_mutations.yaml" in known
    ledger = {p: r["key"] for p, r in known.items()}
    (root / "tests" / "pins" / "test_p.py").write_text("def test_q(): pass\n", encoding="utf-8")
    assert [r["plan"] for r in proofs.pick(ledger, root)] == ["kits/a/mutations.yaml"]


def _said(text, rc):
    return lambda cmd, **kw: subprocess.CompletedProcess(cmd, rc, text, "")


def test_how_one_plan_went_is_read_from_the_tools_own_total():
    row = {"plan": "tests/a_mutations.yaml", "tests": ["tests/test_a.py"], "key": "k"}
    assert proofs.prove(row, run=_said("CAUGHT a\n2 caught, 0 survived, 0 refused\n", 0))["state"] == "clean"
    r = proofs.prove(row, run=_said("SURVIVED a.py: the rule\n1 caught, 1 survived, 0 refused\n", 3))
    assert r["state"] == "survived" and r["lines"] == ["SURVIVED a.py: the rule"]
    assert proofs.prove(row, run=_said("REFUSED a.py: text gone\n0 caught, 0 survived, 1 refused\n", 2))["state"] == "refused"
    assert proofs.prove(row, run=_said("the test fails untouched\n", 2))["state"] == "red"
    assert proofs.prove({**row, "tests": []}, run=None)["state"] == "red"


def test_g19_473_a_row_whose_test_never_ended_is_not_named_like_a_dead_swap_text(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "a.py").write_text("LIMIT = 3\n", encoding="utf-8")
    (tmp_path / "tests" / "a_mutations.yaml").write_text(
        "- {file: a.py, swap: ['LIMIT = 3', 'LIMIT = None'], why: no limit}\n"
        "- {file: a.py, swap: ['GONE = 1', 'GONE = 2'], why: dead text}\n", encoding="utf-8")
    said = "REFUSED  a.py: no limit\nREFUSED  a.py: dead text\n0 caught, 0 survived, 2 refused\n"
    for plan in ("tests/a_mutations.yaml", "tests/a_mutations.yaml#0"):
        hung, dead = proofs.prove({"plan": plan, "tests": ["tests/test_a.py"], "key": "k"}, root=tmp_path, run=_said(said, 2))["lines"]
        assert hung.startswith("TIMED OUT") and hung.endswith("a.py: no limit")
        assert dead == "REFUSED  a.py: dead text"


def test_only_a_clean_plan_is_remembered_and_a_survivor_turns_the_run_red(tmp_path, capsys):
    rows = [{"plan": "tests/admission_mutations.yaml", "key": "1", "state": "clean", "lines": []},
            {"plan": "tests/accept_mutations.yaml", "key": "2", "state": "survived", "lines": ["SURVIVED x"]}]
    known, bad = proofs.join({"tests/b.yaml": "9"}, rows)
    assert known == {"tests/admission_mutations.yaml": "1", "tests/b.yaml": "9"} and [r["key"] for r in bad] == ["2"]
    ledger = tmp_path / "proofs.json"
    (tmp_path / "got").mkdir()
    (tmp_path / "got" / "proofs-1.json").write_text(json.dumps(rows), encoding="utf-8")
    assert proofs.main(["join", "--ledger", str(ledger), str(tmp_path / "got")]) == 3
    assert "::warning file=tests/accept_mutations.yaml::survived" in capsys.readouterr().out
    (tmp_path / "got" / "proofs-1.json").write_text(json.dumps(rows[:1]), encoding="utf-8")
    assert proofs.main(["join", "--ledger", str(ledger), str(tmp_path / "got")]) == 0


def test_a_plan_whose_machine_was_lost_turns_the_run_red_and_is_named(tmp_path, capsys):
    """2026-12-26: part 20 of 24 lost its machine after two hours; seven plans had no result and the verdict counted 173."""
    picked = [{"plan": "tests/a_mutations.yaml", "key": "1", "tests": ["tests/test_a.py"]},
              {"plan": "tests/b_mutations.yaml", "key": "2", "tests": ["tests/test_b.py"]}]
    done = [{**picked[0], "state": "clean", "lines": []}]
    gone = proofs.lost(picked, done)
    assert [(r["plan"], r["state"]) for r in gone] == [("tests/b_mutations.yaml", "lost")] and proofs.lost(picked[:1], done) == []
    got, ledger = tmp_path / "got", tmp_path / "proofs.json"
    got.mkdir()
    (got / "proofs-1.json").write_text(json.dumps(done), encoding="utf-8")
    (got / "picked.json").write_text(json.dumps(picked), encoding="utf-8")
    assert proofs.main(["join", "--ledger", str(ledger), str(got)]) == 3
    said = capsys.readouterr().out
    assert "PROOFS 2 run: 1 clean, 1 not" in said and "::warning file=tests/b_mutations.yaml::lost" in said
    assert "tests/b_mutations.yaml" not in json.loads(ledger.read_text(encoding="utf-8"))     # never remembered as proven
    (got / "picked.json").unlink()                         # a run that kept no picked list is judged as before
    assert proofs.main(["join", "--ledger", str(ledger), str(got)]) == 0


def test_every_plan_of_this_repository_names_a_test_that_exists():
    assert [r["plan"] for r in proofs.pick({}) if not r["tests"]] == []


def test_the_workflow_runs_every_night_and_caps_no_machines():
    """No cap (owner, 2026-12-27); the parts of a whole run are counted by the pick step (tests/test_gh_limits.py). A cap of 10
    was typed here from 2026-12-24 to 27 with no look at the measurement: a whole run waited in three waves."""
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "proofs.yml").read_text(encoding="utf-8"))
    assert (wf.get("on") or wf[True])["schedule"] and "max-parallel" not in wf["jobs"]["prove"]["strategy"]
    assert "--shards" not in (ROOT / ".github" / "workflows" / "proofs.yml").read_text(encoding="utf-8")      # a part for every machine: the picker counts
    said = (ROOT / ".github" / "workflows" / "proofs.yml").read_text(encoding="utf-8")
    assert '--only "$ONLY" --split "$SPLIT"' in said and '--of "$OF"' in said and "needs.pick.outputs.of" in said


def test_named_plans_run_alone_and_a_plan_can_be_split_into_one_row_a_rule(tmp_path, capsys):
    """2026-12-27: tests/liveness_mutations.yaml lost its machine three nights; a lost machine keeps no log, so only a run
    that holds one rule a machine can name the rule."""
    rows = [{"plan": "tests/a_mutations.yaml", "tests": ["tests/test_a.py"], "key": "1"},
            {"plan": "tests/b_mutations.yaml", "tests": ["tests/test_b.py"], "key": "2"}]
    assert proofs.only(rows, " tests/b_mutations.yaml ,") == rows[1:] and proofs.only(rows, "") == rows
    root = _repo(tmp_path)
    (root / "tests" / "a_mutations.yaml").write_text("# two rules\n- file: a.py\n  swap: ['1', '2']\n- file: a.py\n  swap: ['A', 'B']\n",
                                                     encoding="utf-8")
    assert [r["plan"] for r in proofs.split(rows[:1], root)] == ["tests/a_mutations.yaml#0", "tests/a_mutations.yaml#1"]
    assert proofs.rule_of("tests/a_mutations.yaml#1") == ("tests/a_mutations.yaml", 1)
    assert proofs.rule_of("tests/a_mutations.yaml") == ("tests/a_mutations.yaml", None)
    seen = []

    def run(cmd, **kw):
        seen.append(json.loads(Path(cmd[cmd.index("--plan") + 1]).read_text(encoding="utf-8")))
        return subprocess.CompletedProcess(cmd, 0, "CAUGHT a\n1 caught, 0 survived, 0 refused\n", "")
    assert proofs.prove({**rows[0], "plan": "tests/a_mutations.yaml#1"}, root, run)["state"] == "clean"
    assert seen == [[{"file": "a.py", "swap": ["A", "B"]}]]                    # the second rule, alone
    out, mine = tmp_path / "picked.json", "tests/ci_proofs_mutations.yaml"
    n = len(yaml.safe_load((ROOT / mine).read_text(encoding="utf-8")))
    assert proofs.main(["pick", "--ledger", str(tmp_path / "none.json"), "--out", str(out), "--shards", "24", "--only", mine,
                        "--split", "yes"]) == 0
    assert [r["plan"] for r in json.loads(out.read_text(encoding="utf-8"))] == [f"{mine}#{i}" for i in range(n)]
    assert f"shards={json.dumps(list(range(1, n + 1)))}\nof={n}\n" in capsys.readouterr().out      # one machine a rule
    assert proofs.main(["pick", "--ledger", str(tmp_path / "none.json"), "--out", str(out), "--shards", "24", "--only", mine]) == 0
    assert "shards=[1]\nof=1\n" in capsys.readouterr().out


def test_what_a_proof_left_running_is_named_and_stopped_and_a_stranger_is_not(capsys, tmp_path):
    """The mark in the environment finds a program whose parent ended; one without the mark is never touched."""
    sleeper, started = [sys.executable, "-c", "import time; time.sleep(60)"], []
    stranger = subprocess.Popen(sleeper)

    def run(cmd, **kw):
        started.append(subprocess.Popen(sleeper, env=kw["env"]))
        return subprocess.CompletedProcess(cmd, 0, "CAUGHT a\n1 caught, 0 survived, 0 refused\n", "")
    try:
        r = proofs.prove({"plan": "tests/a_mutations.yaml", "tests": ["tests/test_a.py"], "key": "k"}, run=run)
        assert r["state"] == "clean" and len(r["left"]) == 1 and r["left"][0].startswith(f"{started[0].pid} used ")
        assert started[0].wait(timeout=30) is not None and stranger.poll() is None
        got = tmp_path / "got"
        got.mkdir()
        (got / "proofs-1.json").write_text(json.dumps([r]), encoding="utf-8")
        assert proofs.main(["join", "--ledger", str(tmp_path / "proofs.json"), str(got)]) == 0     # named, not red
        assert "tests/a_mutations.yaml left 1 program(s) running, stopped by the run" in capsys.readouterr().out
    finally:
        for p in [stranger, *started]:
            p.kill()
            p.wait()


def test_the_test_file_of_a_broken_module_runs_too(tmp_path):
    """2026-12-24, the first run on GitHub: a rule of orchestrate_load.py "held by no test"; the plan's command named only
    tests/test_admission.py, and tests/test_orchestrate_load.py holds it."""
    (tmp_path / "tests").mkdir()
    for n in ("test_a.py", "test_b.py"):
        (tmp_path / "tests" / n).write_text("")
    text = "- file: fieldkit/b/core.py\n- file: fieldkit/a.py\n- file: fieldkit/c.py\n"
    assert proofs.with_own_tests(["tests/test_a.py::test_x"], text, tmp_path) == ["tests/test_a.py::test_x", "tests/test_b.py"]
    assert proofs.with_own_tests(["tests/test_a.py", "-k", "one"], text, tmp_path) == ["tests/test_a.py", "-k", "one"]


def _weak(tmp_path):
    root = _repo(tmp_path)
    (root / "tests" / "test_b.py").write_text("def test_b(): pass\n", encoding="utf-8")
    line = "SURVIVED a.py: the rule"
    return root, {"plan": "tests/a_mutations.yaml", "tests": ["tests/test_a.py"], "key": "k"}, line


def test_a_rule_that_another_test_file_holds_is_not_weak(tmp_path):
    root, row, line = _weak(tmp_path)
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        text = "CAUGHT   a.py: the rule\n1 caught, 0 survived, 0 refused\n" if "tests/test_b.py" in cmd else \
            f"{line}\n0 caught, 1 survived, 0 refused\n"
        return subprocess.CompletedProcess(cmd, 0 if "tests/test_b.py" in cmd else 3, text, "")

    cmap = {"tests": {"tests/test_b.py::test_b": {"a.py": [[1, 1]]}, "tests/test_a.py::test_one": {"a.py": [[1, 1]]},
                      "tests/test_gone.py::test_x": {"a.py": [[1, 1]]}}}
    first = proofs.prove(row, root, run)
    assert first["state"] == "survived" and first["weak"] == {"0": line}
    rule = proofs.rules_of(row["plan"], root)[0]
    assert proofs.others(rule, row["tests"], cmap, root) == ["tests/test_b.py"]
    assert proofs.others(rule, row["tests"], {}, root) == []
    done = proofs.look_again(first, lambda x: proofs.others(x, row["tests"], cmap, root), root, run)
    assert done["state"] == "clean" and done["lines"] == [] and len(ran) == 2
    still = proofs.look_again(first, lambda x: ["tests/test_a.py"], root, run)
    assert still["state"] == "survived" and still["lines"] == [line] and still["weak"] == {"0": line}


def test_the_look_on_windows_replaces_the_first_one(tmp_path):
    first = {"plan": "tests/a_mutations.yaml", "state": "survived", "lines": ["SURVIVED x"], "weak": {"0": "SURVIVED x"}}
    (tmp_path / "proofs-7.json").write_text(json.dumps([first]), encoding="utf-8")
    assert [r["state"] for r in proofs.results_of(tmp_path)] == ["survived"]
    (tmp_path / "proofs-w1.json").write_text(json.dumps([{**first, "state": "clean", "lines": [], "weak": {}}]), encoding="utf-8")
    assert [r["state"] for r in proofs.results_of(tmp_path)] == ["clean"]


def test_a_red_run_names_every_surviving_row_and_counts_rows_not_lists(tmp_path, capsys):
    long = "SURVIVED a.py: " + "x" * 280
    rows = [{"plan": "tests/a_mutations.yaml", "key": "1", "state": "survived", "lines": [long, "SURVIVED b.py: second", "SURVIVED c.py: third"]},
            {"plan": "tests/b_mutations.yaml", "key": "2", "state": "survived", "lines": ["SURVIVED d.py: fourth"]}]
    (tmp_path / "got").mkdir()
    (tmp_path / "got" / "proofs-1.json").write_text(json.dumps(rows), encoding="utf-8")
    assert proofs.main(["join", "--ledger", str(tmp_path / "l.json"), str(tmp_path / "got")]) == 3
    out = capsys.readouterr().out
    assert "4 row(s) to repair" in out
    assert out.count("::warning file=tests/a_mutations.yaml::survived") == 3 and "SURVIVED c.py: third" in out


def test_a_slow_plan_is_listed_with_its_tests():
    rows = [{"plan": "a.yaml", "seconds": 121, "tests": ["tests/test_a.py"]},
            {"plan": "b.yaml", "seconds": 120, "tests": ["tests/test_b.py"]},
            {"plan": "c.yaml", "seconds": 855, "tests": []}]
    out = proofs.slow(rows)
    assert len(out) == 2
    assert out[0].startswith("c.yaml needed 855 s") and "none named" in out[0]
    assert "tests/test_a.py" in out[1]
