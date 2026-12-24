"""G17.29 D0: no old session reader may go while parity.yaml still has a gap for it. The checks are in
rust/gorilla-audit/parity_check.py; parity.yaml is regenerated from the code by parity_gen.py."""
import copy
import importlib.util
import sys
from pathlib import Path

import yaml

CRATE = Path(__file__).resolve().parents[1] / "rust" / "gorilla-audit"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, CRATE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


chk, gen = _load("parity_check"), _load("parity_gen")
DATA = yaml.safe_load((CRATE / "parity.yaml").read_text(encoding="utf-8"))


def test_parity_yaml_is_complete_and_every_rust_verb_exists():
    assert chk.problems(DATA, chk.binary()) == []


def test_parity_yaml_matches_the_code_so_no_capability_is_missing(capsys):
    rc = gen.main(["--check"])
    assert rc == 0, "run: python rust/gorilla-audit/parity_gen.py\n" + capsys.readouterr().err[:3000]



def test_asking_for_help_or_a_mistyped_option_writes_nothing(monkeypatch, tmp_path, capsys):
    """2026-12-22: `parity_gen.py --help` rewrote parity.yaml: a look at the help changed a tracked file."""
    out = tmp_path / "parity.yaml"
    out.write_text("untouched\n", encoding="utf-8")
    monkeypatch.setattr(gen, "OUT", out)
    assert gen.main(["--help"]) == 0 and "--check" in capsys.readouterr().out
    assert gen.main(["-h"]) == 0
    assert gen.main(["--chek"]) == 2 and "unknown option --chek" in capsys.readouterr().err
    assert gen.main(["--add", "--dry-run"]) == 2
    assert out.read_text(encoding="utf-8") == "untouched\n"


def test_a_missing_row_is_put_in_and_no_other_line_moves():
    text = (CRATE / "parity.yaml").read_text(encoding="utf-8")
    for gone in ("capture:fn:cli._one_recipe", "cost:opt:--bill", DATA["commands"]["kpi"]["entries"][0]["id"]):
        cut = _without(text, gone)
        assert f"- id: {gone}\n" not in cut
        back, added = gen.add_missing(cut, DATA)
        assert added == [gone]
        assert yaml.safe_load(back) == DATA
        assert _without(back, gone) == cut                 # nothing but the row came in


def _without(text, eid):
    lines, out, skip = text.splitlines(keepends=True), [], False
    for x in lines:
        if x.lstrip().startswith("- id: "):
            skip = x.strip() == f"- id: {eid}"
        elif skip and not x.startswith("      "):
            skip = False
        if not skip:
            out.append(x)
    return "".join(out)


def test_a_change_to_any_reader_the_map_lists_runs_this_file():
    from fieldkit import testcost
    for mods, _pat, _wave in gen.COMMANDS.values():
        for m in mods:
            assert Path(__file__).name in {Path(t).name for t in testcost.plan(CRATE.parents[1], paths=[m])["tests"]}, m


def test_all_18_commands_and_the_cost_options_are_listed():
    assert set(chk.COMMANDS) <= set(DATA["commands"])
    for c, opts in chk.MUST_HAVE.items():
        assert set(opts) <= {e["what"] for e in DATA["commands"][c]["entries"]}


def test_it_fails_when_an_old_reader_is_deleted_with_a_gap():
    d = copy.deepcopy(DATA)
    d["commands"]["metrics"]["modules"] = ["fieldkit/no_such_reader.py"]
    d["commands"]["metrics"]["entries"][0] = dict(d["commands"]["metrics"]["entries"][0], status="gap", wave=1)   # the gap is made here: no real row is one
    assert any("metrics: old reader" in p for p in chk.problems(d))


def test_it_fails_when_a_capability_is_missing():
    d = copy.deepcopy(DATA)
    d["commands"]["cost"]["entries"] = [e for e in d["commands"]["cost"]["entries"] if e["what"] != "--bill"]
    assert any("--bill is missing" in p for p in chk.problems(d))


def test_it_fails_when_a_rust_verb_is_not_in_the_help():
    d = copy.deepcopy(DATA)
    e = next(x for x in d["commands"]["cost"]["entries"] if x["id"] == "cost:opt:--date")
    e["flag"] = "--no-such-flag-anywhere"
    assert any("cost:opt:--date" in p for p in chk.problems(d, chk.binary()))
    e["flag"], e["rust"] = "", "nosuchverb"
    assert any("cost:opt:--date" in p for p in chk.problems(d, chk.binary()))


def test_it_fails_when_proven_by_names_a_test_that_does_not_exist():
    """2026-12-22: 38 wave 1 rows named tests/test_session_parity_w1.py, a file that was never committed."""
    d = copy.deepcopy(DATA)
    e = next(x for x in d["commands"]["cost"]["entries"] if x.get("proven_by"))
    for ref in ("tests/test_no_such_file.py::test_x", "tests/test_session_parity.py::test_no_such_test", "tests/test_session_parity.py"):
        e["proven_by"] = ref
        assert any(e["id"] in p and "does not exist" in p for p in chk.problems(d)), ref


def test_with_no_built_program_only_help_text_is_read(monkeypatch, tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "help.rs").write_text("ga realverb", encoding="utf-8")
    (tmp_path / "src" / "own.rs").write_text('pub const HELP: &str = "ga ownverb --documented";\n"--parsed-but-undocumented"',
                                             encoding="utf-8")
    monkeypatch.setattr(chk, "CRATE", tmp_path)
    text = chk.rust_help("realverb", None)
    assert "realverb" in text and "ownverb --documented" in text and "--parsed-but-undocumented" not in text


def test_a_wave_is_open_while_a_row_is_a_gap_or_unproven():
    row = {"id": "r", "wave": 1, "status": "rust", "proven_by": "t"}
    data = lambda **kw: {"commands": {"c": {"entries": [{**row, **kw}]}}}   # noqa: E731
    assert chk.wave_open(data(), "1") == []
    assert "gap" in chk.wave_open(data(status="gap"), "1")[0]
    assert "proven_by" in chk.wave_open(data(proven_by=None), "1")[0]
    assert chk.wave_open(data(), "9")


def test_agent_sessions_has_no_gap_left_and_every_row_names_its_test():
    rows = DATA["commands"]["agent-sessions"]["entries"]
    assert [e["id"] for e in rows if e["status"] != "rust"] == []
    assert all(e.get("proven_by") and e.get("proof") for e in rows)
    assert next(h for h in DATA["hooks"] if h["command"] == "agent-sessions")["status"] == "rust"


def test_it_fails_when_a_row_names_a_test_that_does_not_exist():
    d = copy.deepcopy(DATA)
    e = next(x for x in d["commands"]["agent-sessions"]["entries"] if x["id"] == "agent-sessions:verb:table")
    e["proven_by"] = "tests/test_session_w2_agents_parity.py::test_no_such_test"
    assert any("agent-sessions:verb:table" in p and "proven_by" in p for p in chk.problems(d, chk.binary()))



def test_with_no_built_program_a_module_counts_by_its_help_text_only():
    """2026-12-22: `ga metrics` prints its own HELP (counters_w2c.rs); the check read help.rs and main.rs only: main red."""
    text = chk.rust_help("metrics report", None)
    assert "--transcripts" in text and "--handovers" in text
    assert "fn transcripts(" not in text                 # the parser of the module is not its help


def test_ci_runs_every_proof_the_map_names():
    """12 of 13 proof files only ever skipped: the job that builds the program ran one by name (2026-12-22)."""
    files = chk.proof_files(DATA)
    assert len(files) > 1 and all((CRATE.parents[1] / f).is_file() for f in files)
    named = {e["proven_by"].partition("::")[0] for c in DATA["commands"].values() for e in c["entries"] if e.get("proven_by")}
    assert set(files) == named
    script = (CRATE.parents[1] / ".github" / "e2e" / "gorilla_audit.py").read_text(encoding="utf-8")
    assert "parity_check.proof_files(" in script and "parity_check.proof_problem(" in script


def test_a_skipped_or_failed_proof_is_no_proof():
    skip = "SKIPPED [7] tests/test_x.py:1: the built gorilla-audit is not here\n5 passed, 7 skipped"
    assert "nothing was compared" in chk.proof_problem(0, skip, ["tests/test_x.py"])
    assert chk.proof_problem(1, "1 failed", ["tests/test_x.py"]) and chk.proof_problem(0, "", [])
    assert chk.proof_problem(0, "5 passed", ["tests/test_x.py"]) == ""


def test_it_fails_on_any_command_row_that_is_still_a_gap():
    d = copy.deepcopy(DATA)
    e = d["commands"]["cost"]["entries"][0]
    e.update(status="gap", wave=next(iter(d.get("waves") or {1: 1})))   # a gap with a listed wave must still fail
    assert any(e["id"] in p and "still a gap" in p for p in chk.problems(d))


def test_a_push_that_changes_a_listed_reader_wakes_the_parity_gate():
    """PR 2828: a new function in kpi.py was found by a whole CI run, not by the 2-second check before the push."""
    import fnmatch
    from pathlib import Path

    import yaml
    root = Path(__file__).resolve().parents[1]
    gates = {g["id"]: g for g in yaml.safe_load((root / "fieldkit/method/preflight.yaml").read_text(encoding="utf-8"))["gates"]}
    read = [f for files, *_ in gen.COMMANDS.values() for f in files]
    for name in ("parity-map", "parity-settled"):        # listed, and settled: a listed gap is red in CI too
        assert read and not [f for f in read if not any(fnmatch.fnmatch(f, w) for w in gates[name]["when"])], name


def test_the_audit_proof_never_waits_for_stderr_without_a_deadline():
    """G19.56: a bare readline() loop blocked the e2e job until the platform ended it."""
    script = (CRATE.parents[1] / ".github" / "e2e" / "gorilla_audit.py").read_text(encoding="utf-8")
    assert "p.stderr.readline()" not in script and "timeout=STDERR_SILENCE_S" in script


def test_a_new_helper_is_settled_like_the_function_it_was_cut_from():
    text = (CRATE / "parity.yaml").read_text(encoding="utf-8")
    like = "cost:fn:cost_daily.from_cable"
    row = "    - id: cost:fn:cost_daily.zz\n      kind: routine\n      what: x\n      status: gap\n      wave: 1\n"
    grown = text.replace(f"    - id: {like}\n", row + f"    - id: {like}\n")
    rows = {e["id"]: e for e in yaml.safe_load(gen.settle(grown, "cost:fn:cost_daily.zz", like))["commands"]["cost"]["entries"]}
    new, old = rows["cost:fn:cost_daily.zz"], rows[like]
    assert (new["status"], new["why"], new["what"]) == ("keep-python", old["why"], "x")
    assert gen.main(["--settle", "no:such:row", like]) == 2


def test_the_end_to_end_proofs_ask_instead_of_waiting_and_start_few_programs():
    from pathlib import Path
    e2e = Path(__file__).resolve().parents[1] / ".github" / "e2e"
    server, many = ((e2e / n).read_text(encoding="utf-8") for n in ("hookd.py", "many.py"))
    assert "time.sleep(5)" not in server and "socket.create_connection" in server
    assert '"--files", few, "--one"' in many and "for i in range(20)" in many
