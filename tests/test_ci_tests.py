"""CI test selection (.github/ci_tests.py, R7 in docs/HARNESS-PLAN.md): the plan is faked, nothing runs pytest."""
import importlib.util
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("ci_tests", Path(__file__).resolve().parents[1] / ".github" / "ci_tests.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


@pytest.fixture(autouse=True)
def _not_inside_a_batch_run(monkeypatch):
    """These tests run INSIDE GitHub Actions: in a batch PR's own run GITHUB_HEAD_REF is night/batch-* and the event
    body says full, so selection() answered "the whole suite" to every test (batch 2026-12-15 22:48 went red on
    test_full_when_asked_or_no_before, test_docs_only_runs_nothing, test_only_the_covering_tests). A test sets them."""
    for k in ("GITHUB_HEAD_REF", "GITHUB_EVENT_PATH", "GITHUB_EVENT_NAME", "GITHUB_BASE_REF"):
        monkeypatch.delenv(k, raising=False)



def test_required_statuses_depend_on_the_e2e_verdict():
    import yaml

    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load((root / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
    gate = workflow["jobs"]["test"]
    assert {"e2e", "e2e-l15", "e2e-pack"} <= set(gate["needs"])
    assert gate["name"] == "test (${{ matrix.os }})"
    step = gate["steps"][0]
    for result in ("MAIN_RESULT", "L15_RESULT", "PACK_RESULT"):
        assert f'test "${result}" = success || exit 1' in step["run"]


def test_the_required_statuses_are_judged_on_linux_and_a_red_shard_still_turns_its_own_name_red():
    """The aggregator only compares result words, so it never needs a Windows machine (2026-12-22: 3 min behind 44
    waiting Windows jobs for a 4 s step). Each name still reads the shards of the OS it names, and anything but
    `success` (failure, cancelled, skipped) is red."""
    import yaml

    root = Path(__file__).resolve().parents[1]
    gate = yaml.safe_load((root / ".github/workflows/tests.yml").read_text(encoding="utf-8"))["jobs"]["test"]
    assert gate["runs-on"] == "ubuntu-latest"
    assert gate["name"] == "test (${{ matrix.os }})" and gate["if"] == "always()"
    assert gate["strategy"]["matrix"]["os"] == ["windows-latest", "ubuntu-latest"]
    assert set(gate["needs"]) == {"selection", "coverage", "e2e", "e2e-l15", "e2e-pack", "shard-windows-latest",
                                  "shard-ubuntu-latest"}
    run = gate["steps"][0]["run"]
    assert "result=\"${{ needs[format('shard-{0}', matrix.os)].result }}\"" in run     # the shards of the NAMED OS
    assert 'test "$result" = "success"' in run and 'test "$result" = "skipped"' in run
    assert 'test "${{ needs.coverage.result }}" = success || exit 1' in run


def test_ci_shard_reports_a_stall_and_leaves_other_shards_independent(monkeypatch, tmp_path, capsys):
    from contextlib import nullcontext

    from fieldkit.core import contain, liveness

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("RUNNER_OS", "fixture")
    monkeypatch.delenv("FIELDKIT_STEP_BUDGET_S", raising=False)
    monkeypatch.setattr(liveness, "beacon", lambda *args: nullcontext(None))
    calls = []

    def run(cmd, **kwargs):
        path = kwargs["stdout_path"]
        calls.append(path.name)
        assert kwargs["deadline_s"] >= 600 and kwargs["idle_s"] == 360
        path.write_text("test started\n", encoding="utf-8")
        kwargs["on_tick"]()
        return (contain.Outcome("stalled", 124, seconds=361, why="owned process stopped")
                if len(calls) == 1 else contain.Outcome("ok", 0, seconds=1))

    monkeypatch.setattr(contain, "run", run)
    assert ci.run_tests(["fixture"], ["tests/test_ci_tests.py"], "1/4") == 124
    assert ci.run_tests(["fixture"], ["tests/test_ci_templates.py"], "2/4") == 0
    assert calls == ["fieldkit-pytest-1.log", "fieldkit-pytest-2.log"]
    assert "stalled in 361.0s: owned process stopped" in capsys.readouterr().out




def test_per_file_release_evidence_refuses_skipped_cases_and_changed_context(tmp_path):
    path = Path(__file__).resolve().parents[1] / ".github" / "ci_file_proof.py"
    loader = importlib.util.spec_from_file_location("ci_file_proof", path)
    proof = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(proof)
    report = tmp_path / "report.xml"
    report.write_text('<testsuite><testcase file="tests\\test_a.py"/><testcase file="tests/test_b.py"/>'
                      '<testcase file="tests/test_b.py"><skipped/></testcase>'
                      '<testcase file="tests/test_c.py"><failure/></testcase></testsuite>', encoding="utf-8")
    selected = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_d.py"]
    identity = {"tree": "tree-1", "image": "image-1", "packages": "versions-1"}
    receipt = tmp_path / "proof.json"
    declarations = {selected[0]: ["fixture/shared.json"]}
    inputs = proof.scoped_inputs(selected, declarations, lookup=lambda p: p + "-first")
    proof.write_receipt(receipt, report, selected, identity, inputs)
    prior = json.loads(receipt.read_text(encoding="utf-8"))
    assert proof.missing_files(selected, identity, [prior]) == selected[1:]
    for change in (dict(identity, tree="tree-2"), dict(identity, image="image-2"), dict(identity, packages="versions-2")):
        assert proof.missing_files(selected, change, [prior]) == selected
    moved = dict(identity, tree="tree-2")
    assert proof.missing_files(selected, moved, [prior], inputs) == selected[1:]
    changed_inputs = proof.scoped_inputs(selected, declarations,
                                         lookup=lambda p: p + ("-second" if p == "fixture/shared.json" else "-first"))
    assert proof.missing_files(selected, moved, [prior], changed_inputs) == selected
    assert proof.missing_files(selected, dict(moved, image="other"), [prior], inputs) == selected

    run = {"head_sha": "sha", "head_repository": {"full_name": "owner/fieldkit"}, "status": "completed",
           "conclusion": "success", "event": "pull_request", "path": ".github/workflows/tests.yml"}
    assert proof.trusted_run(run, "owner/fieldkit", "sha")
    assert not proof.trusted_run(dict(run, head_repository={"full_name": "fork/fieldkit"}), "owner/fieldkit", "sha")
    assert not proof.trusted_run(dict(run, conclusion="failure"), "owner/fieldkit", "sha")

    release_file = "tests/test_releasecandidate.py"
    report.write_text('<testsuite><testcase file="' + release_file + '" time="0.042" '
                      'name="test_draft_recovers_an_interrupted_upload_without_changing_latest"/></testsuite>',
                      encoding="utf-8")
    proof.write_receipt(receipt, report, [release_file], identity, {})
    assert json.loads(receipt.read_text(encoding="utf-8"))["fixture_seconds"] == {"release": 0.042}


def test_merge_runs_only_selected_files_without_matching_evidence(monkeypatch):
    selected = ["tests/test_ci_tests.py", "tests/test_releasecandidate.py"]
    monkeypatch.setattr(ci, "selection", lambda *_: (selected, "merge fixture"))
    monkeypatch.setenv("FIELDKIT_REUSE_CI", "1")
    monkeypatch.setenv("FIELDKIT_CI_READ_TOKEN", "fixture")
    monkeypatch.delenv("FIELDKIT_TEST_EVIDENCE", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)   # hermetic: on a runner the code would really start pytest

    def reuse(files, token):
        assert files == selected and token == "fixture"
        return selected[1:]

    def run(command):
        assert command[-1:] == selected[1:]
        assert "FIELDKIT_CI_READ_TOKEN" not in os.environ
        return 0

    monkeypatch.setitem(sys.modules, "ci_file_proof", types.SimpleNamespace(reuse=reuse))
    monkeypatch.setattr(ci.subprocess, "call", run)
    assert ci.main(["ci_tests.py", "main", "--merged"]) == 0


def test_shards_use_one_checkout_bound_selection(tmp_path, monkeypatch):
    head = "a" * 40
    manifest = tmp_path / "selection.json"
    selected = ["tests/test_ci_tests.py"]
    monkeypatch.setattr(ci, "checkout_head", lambda: head)
    monkeypatch.setattr(ci, "selection", lambda *_: (selected, "common fixture"))
    assert ci.main(["ci_tests.py", "base", "--write-selection", str(manifest)]) == 0
    assert ci.read_selection(manifest, head) == (selected, "common fixture")
    with pytest.raises(ValueError, match="checked out commit"):
        ci.read_selection(manifest, "b" * 40)
    manifest.write_text(json.dumps({"schema": 1, "head": head, "tests": ["tests/../../other"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid test paths"):
        ci.read_selection(manifest, head)


def fake(monkeypatch, plan=None, out=None):
    def run(cmd, **kw):
        return types.SimpleNamespace(returncode=0, stdout=out if out is not None else json.dumps(plan))
    monkeypatch.setattr(ci.subprocess, "run", run)


def test_full_when_asked_or_no_before():
    assert ci.selection("full")[0] is None
    assert ci.selection("0" * 40)[0] is ci.REFUSED
    assert ci.selection("")[0] is ci.REFUSED


def test_only_the_covering_tests(monkeypatch):
    fake(monkeypatch, {"tests": ["tests\\test_b.py", "tests/test_a.py"], "unmapped": [], "docs_only": False})
    assert ci.selection("origin/main")[0] == ["tests/test_a.py", "tests/test_b.py"]


def test_docs_only_runs_nothing(monkeypatch):
    fake(monkeypatch, {"tests": [], "unmapped": [], "docs_only": True})
    assert ci.selection("origin/main") == ([], "no code changed - no tests")


def test_no_code_runs_nothing_even_when_docs_only_is_false(monkeypatch):
    fake(monkeypatch, {"tests": [], "unmapped": [], "docs_only": False, "no_code": True})
    assert ci.selection("origin/main") == ([], "no code changed - no tests")


def test_unmapped_refuses_and_never_runs_the_whole_suite_but_mutation_plans_select_normally(monkeypatch):
    fake(monkeypatch, {"tests": ["tests/test_a.py"], "unmapped": ["fieldkit/x.py"], "docs_only": False})
    tests, why = ci.selection("origin/main")
    assert tests is ci.REFUSED and "fieldkit/x.py" in why and "testmap.yaml" in why
    fake(monkeypatch, {"tests": ["tests/test_a.py"], "unmapped": ["tests/x_mutations.yaml"], "docs_only": False})
    assert ci.selection("origin/main")[0] == ["tests/test_a.py"]


def test_no_answer_from_testcost_refuses_never_the_whole_suite(monkeypatch):
    fake(monkeypatch, out="Traceback ...")
    assert ci.selection("origin/main")[0] is ci.REFUSED


def test_a_refused_selection_fails_ci_in_seconds_and_runs_no_pytest(monkeypatch, capsys):
    fake(monkeypatch, {"tests": [], "unmapped": ["fieldkit/x.py"], "docs_only": False})
    called = []
    monkeypatch.setattr(ci, "run_checked", lambda *a, **k: called.append(a) or 0)     # every door to pytest goes through it
    assert ci.main(["ci_tests.py", "origin/main"]) == 1 and not called
    assert "REFUSED - no test was run" in capsys.readouterr().out


@pytest.mark.parametrize("changed", ["tests/conftest.py", "fieldkit/method/leakguard.py"])
def test_a_file_that_judges_every_test_runs_the_whole_suite_in_the_pull_request(monkeypatch, changed):
    fake(monkeypatch, {"tests": ["tests/test_leakguard.py"], "unmapped": [], "docs_only": False, "changed": [changed]})
    tests, why = ci.selection("origin/main")
    assert tests is None and "whole suite" in why
    fake(monkeypatch, {"tests": ["tests/test_x.py"], "unmapped": [], "docs_only": False, "changed": ["fieldkit/x.py"]})
    assert ci.selection("origin/main")[0] == ["tests/test_package_wide_scans.py", "tests/test_x.py"]


def test_a_change_with_code_also_runs_the_tests_that_read_every_module(monkeypatch):
    """G19.507 step 6: a change that skipped the package-wide scans was green alone and red in the batch."""
    assert Path("tests/test_package_wide_scans.py").is_file()           # the case is there
    fake(monkeypatch, {"tests": ["tests/test_x.py"], "unmapped": [], "docs_only": False, "changed": ["fieldkit/x.py"]})
    assert "tests/test_package_wide_scans.py" in ci.selection("origin/main")[0]
    fake(monkeypatch, {"tests": [], "unmapped": [], "docs_only": True, "changed": ["docs/x.md"]})
    assert ci.selection("origin/main")[0] == []


def test_only_full_runs_the_whole_suite():
    assert ci.selection("full")[0] is None


@pytest.mark.parametrize("tests,code", [([], 0)])
def test_main_runs_nothing_for_an_empty_selection(monkeypatch, tests, code):
    monkeypatch.setattr(ci, "selection", lambda base, merged=False: (tests, "none"))
    monkeypatch.setattr(ci, "run_checked", lambda *a, **k: pytest.fail("pytest must not run"))
    assert ci.main(["x", "origin/main"]) == code


def _git(repo, *a):
    import subprocess
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                          capture_output=True, text=True, check=True).stdout


def _merge_repo(tmp_path, main_moved):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a").write_text("1")
    _git(tmp_path, "add", "-A"); _git(tmp_path, "commit", "-qm", "base")
    _git(tmp_path, "checkout", "-qb", "pr")
    (tmp_path / "b").write_text("2")
    _git(tmp_path, "add", "-A"); _git(tmp_path, "commit", "-qm", "pr")
    _git(tmp_path, "checkout", "-q", "main")
    if main_moved:
        (tmp_path / "c").write_text("3")
        _git(tmp_path, "add", "-A"); _git(tmp_path, "commit", "-qm", "main moved")
    _git(tmp_path, "merge", "-q", "--no-ff", "-m", "merge", "pr")


def test_merge_of_an_unmoved_main_is_already_tested(tmp_path, monkeypatch):
    _merge_repo(tmp_path, main_moved=False)
    monkeypatch.chdir(tmp_path)
    assert ci.merged_tree_already_tested() is True
    assert ci.selection("origin/main", merged=True)[0] == []


def test_merge_after_main_moved_is_tested(tmp_path, monkeypatch):
    _merge_repo(tmp_path, main_moved=True)
    monkeypatch.chdir(tmp_path)
    assert ci.merged_tree_already_tested() is False


def _batch_merge_repo(tmp_path, main_moved=False, subject="Merge pull request #7 from owner/night/batch-20261223-1037"):
    _merge_repo(tmp_path, main_moved)
    _git(tmp_path, "commit", "-q", "--amend", "-m", subject)


def test_a_push_of_a_green_batch_on_an_unmoved_main_runs_nothing_again(tmp_path, monkeypatch):
    """G18.82: the batch ran the whole suite on exactly this tree before main moved; the push repeats nothing.
    The nightly run and a run by hand still ask for everything."""
    _batch_merge_repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert ci.batch_merge_already_proven(full=True) is True
    monkeypatch.setattr(ci, "batch_merge_already_proven", lambda head="HEAD", full=None: True)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    tests, why = ci.selection("full")
    assert tests == [] and "exactly this tree" in why
    for event in ("schedule", "workflow_dispatch"):
        monkeypatch.setenv("GITHUB_EVENT_NAME", event)
        assert ci.selection("full")[0] is None, event


def test_a_push_runs_the_whole_suite_when_the_batch_did_not_prove_this_tree(tmp_path, monkeypatch):
    from fieldkit.method import batch

    def unreadable(pol=None):
        raise OSError("no policy")

    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    for name, kw, full in (("moved", {"main_moved": True}, True),
                           ("one-pr", {"subject": "Merge pull request #7 from owner/fix/a-change"}, True),
                           ("plain", {"subject": "merge"}, True),
                           ("selected", {}, False),
                           ("policy-unread", {}, None)):
        repo = tmp_path / name
        repo.mkdir()
        _batch_merge_repo(repo, **kw)
        monkeypatch.chdir(repo)
        if full is None:
            monkeypatch.setattr(batch, "full_suite", unreadable)        # an unreadable policy never skips a test
        assert ci.batch_merge_already_proven(full=full) is False, name
        if full is not False:
            assert ci.selection("full")[0] is None, name


def test_merged_flag_is_off_for_pull_requests(monkeypatch):
    monkeypatch.setattr(ci, "merged_tree_already_tested", lambda head="HEAD": pytest.fail("must not be asked"))
    fake(monkeypatch, {"tests": ["tests/test_a.py"], "unmapped": [], "docs_only": False})
    assert ci.selection("origin/main")[0] == ["tests/test_a.py"]


# -- P9 (2026-11-11): desktop-file-validate without Ubuntu's archive (its DNS was down for hours) --------------------
GH = Path(__file__).resolve().parents[1] / ".github"
DFU = GH / "desktop-file-utils.sh"


def _pinned():
    import re
    t = DFU.read_text(encoding="utf-8")
    return (GH / re.search(r'DEB="\$\(dirname "\$0"\)/(\S+)"', t).group(1)), re.search(r'SHA256="([0-9a-f]{64})"', t).group(1)


def test_the_pinned_package_matches_its_hash_and_both_workflows_use_it_with_a_time_cap():
    import hashlib
    import yaml
    deb, sha = _pinned()
    assert hashlib.sha256(deb.read_bytes()).hexdigest() == sha
    for wf in ("tests.yml", "release.yml"):
        jobs = yaml.safe_load((GH / "workflows" / wf).read_text(encoding="utf-8"))["jobs"]
        steps = (jobs.get("shard-ubuntu-latest") or jobs["test"])["steps"]   # tests.yml: one job per shard
        step = [s for s in steps if "desktop-file-validate" in s.get("name", "")]
        assert len(step) == 1 and step[0]["run"].strip() == "bash .github/desktop-file-utils.sh", wf
        assert 0 < step[0]["timeout-minutes"] <= 10, wf                         # a hung step never eats an hour
        assert not any("apt-get" in str(s.get("run", "")) for s in steps), wf   # apt only inside the script, as fallback


@pytest.mark.skipif(not __import__("shutil").which("sha256sum") or __import__("sys").platform == "win32",
                    reason="the script runs on the Linux runner (bash + sha256sum)")
def test_a_wrong_hash_fails_and_installs_nothing(tmp_path):
    import shutil
    import subprocess
    deb, _ = _pinned()
    (tmp_path / "vendor").mkdir()
    shutil.copy(DFU, tmp_path / DFU.name)
    (tmp_path / "vendor" / deb.name).write_bytes(deb.read_bytes() + b"x")
    log = tmp_path / "calls"
    fake = tmp_path / "fake-sudo"
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n', encoding="utf-8")
    fake.chmod(0o755)
    r = subprocess.run(["bash", str(tmp_path / DFU.name)], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "SUDO": str(fake)})
    assert r.returncode == 1 and "WRONG HASH" in r.stdout, r.stdout + r.stderr
    assert not log.exists()                                                     # no dpkg, no apt fallback


def test_a_batch_pr_runs_the_selection_in_its_body_and_a_normal_pr_does_not(tmp_path):
    ev = tmp_path / "e.json"
    ev.write_text(json.dumps({"pull_request": {"body": 'x\n<!-- fieldkit-batch {"tests": ["tests\\\\a.py", "tests/b.py"]} -->'}}))
    assert ci.batch_selection(str(ev), "night/batch-20261112-0900") == ["tests/a.py", "tests/b.py"]
    assert ci.batch_selection(str(ev), "feat/x") is None            # only a batch branch carries a selection
    ev.write_text(json.dumps({"pull_request": {"body": 'no marker'}}))
    assert ci.batch_selection(str(ev), "night/batch-1") is None     # no marker: the normal selection
    ev.write_text(json.dumps({"pull_request": {"body": '<!-- fieldkit-batch {"tests": null} -->'}}))
    assert ci.batch_selection(str(ev), "night/batch-1") is None     # the tool could not select: normal, never fewer


def test_present_drops_a_deleted_test_file(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("")
    assert ci.present(["tests/test_a.py", "tests/test_gone.py"], root=tmp_path) == ["tests/test_a.py"]


def _file_proof():
    spec = importlib.util.spec_from_file_location("ci_file_proof_c5", Path(__file__).resolve().parents[1] / ".github" / "ci_file_proof.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _receipt(head, nodes, context):
    return {"schema": 3, "context": context, "nodes": nodes, "_head": head}


def test_c5_repair_skips_passed_nodes_outside_the_new_diff():
    proof = _file_proof()
    context = {"image": "x", "python": "3.12", "tree": "t1"}
    nodes = ["tests/test_a.py::test_one", "tests/test_b.py::test_two"]
    skip = proof.skippable_nodes(["tests/test_a.py", "tests/test_b.py"], {**context, "tree": "t2"},
                                 [_receipt("h1", nodes, context)], {"h1": {"tests/test_b.py"}})
    assert skip == {"tests/test_a.py::test_one"}      # b is covered by the new diff, so it runs again


def test_c5_no_reuse_when_the_delta_is_unknown_or_the_environment_differs():
    proof = _file_proof()
    context = {"image": "x", "python": "3.12", "tree": "t1"}
    receipt = _receipt("h1", ["tests/test_a.py::test_one"], context)
    assert proof.skippable_nodes(["tests/test_a.py"], context, [receipt], {}) == set()          # delta failed
    assert proof.skippable_nodes(["tests/test_a.py"], {**context, "python": "3.13"}, [receipt], {"h1": set()}) == set()
    # a receipt that lacks node ids (schema 2) never skips a single test
    assert proof.skippable_nodes(["tests/test_a.py"], context, [{"schema": 2, "context": context, "_head": "h1"}], {"h1": set()}) == set()


def test_owner_rule_a_green_file_whose_sources_did_not_change_is_not_run_again():
    # owner 2026-12-21: after a red, only what failed and what the new change covers runs again
    proof = _file_proof()
    context = {"image": "x", "python": "3.12", "tree": "t1"}
    receipt = {"schema": 3, "context": context, "_head": "h1", "nodes": [],
               "passed": ["tests/test_a.py", "tests/test_b.py"]}         # test_c.py failed: it is not in passed
    files = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]
    why = {}
    same = proof.reusable_files(files, {**context, "tree": "t2"}, [receipt], {"h1": {"tests/test_b.py"}}, why)
    assert same == {"tests/test_a.py"}                 # b is covered by the new change, c failed: both run
    assert proof.reusable_files(files, context, [receipt], {}, why) == set()                    # unknown delta
    assert proof.reusable_files(files, {**context, "python": "3.13"}, [receipt], {"h1": set()}, why) == set()
    assert why == {"change since that run could not be mapped": 1, "other runner image or packages": 1}


def test_a_receipt_that_gives_nothing_always_says_which_of_the_two_reasons():
    # main red at 0 of 74 on 2026-12-21: 17 receipts passed every check and the line said nothing true
    proof = _file_proof()
    context = {"image": "x", "python": "3.12", "tree": "t1"}
    receipt = {"schema": 3, "context": context, "_head": "h1", "nodes": [], "passed": ["tests/test_a.py"]}
    why = {}
    assert proof.reusable_files(["tests/test_a.py"], context, [receipt], {"h1": {"tests/test_a.py"}}, why) == set()
    assert proof.reusable_files(["tests/test_z.py"], context, [receipt], {"h1": set()}, why) == set()
    assert sorted(why) == ["every passed file changed since that head (1 of 1 covered by the change map)",
                           "its passed files are not selected here (e.g. tests/test_a.py vs tests/test_z.py)"]


def test_reuse_plan_takes_whole_green_files_out_of_the_run(monkeypatch, capsys):
    proof = _file_proof()
    context = {"image": {"RUNNER_OS": "Linux"}, "python": "3.12", "tree": "t2"}
    monkeypatch.setattr(proof, "context", lambda: context)
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(proof, "command", lambda *a, **k: "a" * 40)
    old = {**context, "tree": "t1"}
    monkeypatch.setattr(proof, "receipts", lambda *a, **k: iter([{"schema": 3, "context": old, "_head": "a" * 40,
                                                                    "nodes": [], "passed": ["tests/test_a.py"]}]))
    monkeypatch.setattr(proof, "scoped_inputs", lambda files: {})
    monkeypatch.setattr(proof, "delta_files", lambda head: set())
    pending, skip, reused = proof.reuse_plan(["tests/test_a.py", "tests/test_b.py"], repair=True)
    assert pending == ["tests/test_b.py"] and reused == 1
    assert "reused recorded passes for 1 of 2" in capsys.readouterr().out


def test_a_shard_that_reuses_nothing_says_why(monkeypatch, capsys):
    proof = _file_proof()
    context = {"image": {"RUNNER_OS": "Linux"}, "python": "3.12", "tree": "t2"}
    monkeypatch.setattr(proof, "context", lambda: context)
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(proof, "command", lambda *a, **k: "a" * 40)
    monkeypatch.setattr(proof, "receipts", lambda *a, **k: iter([]))
    monkeypatch.setattr(proof, "scoped_inputs", lambda files: {})
    proof.reuse_plan(["tests/test_a.py"], repair=True)
    assert "no earlier run of this pull request left results" in capsys.readouterr().out


def test_a_slow_helper_that_still_makes_progress_is_never_stopped():
    # owner 2026-12-21: old laptops, 4 GB, slow networks - no fixed time limit; slow is not dead
    proof = _file_proof()
    ticks = iter(range(10**6))
    out = proof.command(sys.executable, "-c", "import time; time.sleep(1.5); print('done')",
                        idle=0.3, tick=0.1, sample=lambda proc: next(ticks))      # progress on every sample
    assert out == "done"                              # ran 5 idle windows long and was not stopped


def test_a_helper_with_no_progress_at_all_is_stopped_after_the_idle_window():
    proof = _file_proof()
    with pytest.raises(subprocess.TimeoutExpired):
        proof.command(sys.executable, "-c", "import time; time.sleep(30)", idle=0.3, tick=0.1, sample=lambda proc: 0)


def test_the_idle_window_is_the_ci_watchdogs_own_setting_not_a_new_number():
    from fieldkit.method import ciplan
    assert _file_proof().idle_window() == float(ciplan.load_config()["hang"]["idle"])


def test_c5_the_delta_is_planned_once_per_head_not_once_per_receipt(monkeypatch):
    proof = _file_proof()
    asked = []
    monkeypatch.setattr(proof, "delta_files", lambda head: asked.append(head) or set())
    receipts = [_receipt(h, [], {}) for h in ("h1", "h1", "h2", "h1")] + ["not a receipt"]
    assert proof.deltas_of(receipts) == {"h1": set(), "h2": set()}
    assert asked == ["h1", "h2"]


def test_c5_summary_quotes_reused_and_ran(tmp_path, capsys):
    ci.summary(40, 3, 2, str(tmp_path / "proof.json"))
    assert "ci-tests: reused 40 / ran 3 tests" in capsys.readouterr().out
    data = json.loads((tmp_path / "reuse.json").read_text())
    assert data["reused"] == 40 and data["ran"] == 3

def test_release_reuses_a_green_main_run_and_has_no_probe_job():
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "\n  probe:" not in text                                   # F1.5: the hardware probe job is gone
    assert "\n  reuse:" in text and text.count("needs: [reuse, checks]") == 2    # F1.1: both OS shard sets wait for the lookup
    assert text.count("if: needs.reuse.outputs.run == ''") == 2       # and run only when no green main run exists
    assert "reused green main run" in text                             # the reused run id is logged
    assert "deadline=$((SECONDS+300))" in text and "lookup failed until its 5-minute deadline" in text and "sleep $wait" in text and "|| true" not in text.split("id: find")[1].split("shard-windows")[0]   # G19.63


def test_f16_cheap_checks_run_first_and_shards_wait_for_them():
    import re
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    checks = text.split("\n  checks:\n", 1)[1].split("\n  # F1.1", 1)[0]
    assert "release-page check" in checks and "ps-compat-check" in checks and "timeout-minutes: 3" in checks
    assert text.count("release-page check") == 1                      # moved, not duplicated after the shards
    assert len(re.findall(r"needs: \[reuse, checks\]", text)) == 2    # both OS shard jobs wait for the checks
    assert "checks" in re.search(r"needs: \[(.*shard-windows-latest.*)\]", text).group(1)


def test_no_short_wall_ends_a_shard_that_still_passes_tests():
    """Owner 2026-12-21: no fixed limit gives up on working code. A pull request gets the same bound as main; a stuck
    test is ended by the no-progress watch (fieldkit/method/cistall.py)."""
    import yaml
    wf = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
    for job in ("shard-windows-latest", "shard-ubuntu-latest"):
        step = next(s for s in wf["jobs"][job]["steps"] if s.get("name") == "the tests covering the change")
        assert step["timeout-minutes"] == 90 and int(step["env"]["FIELDKIT_STEP_BUDGET_S"]) == 90 * 60
        assert wf["jobs"][job]["timeout-minutes"] > 90


def test_only_the_no_progress_watch_dumps_a_running_test():
    """Main red 2026-12-23 (run 51427221884): pytest's own dump at 300 s read the stacks of four sweeps that still
    worked; one worker died inside its dump and the shard was red, though the same test then passed."""
    text = (Path(__file__).resolve().parents[1] / ".github" / "ci_tests.py").read_text(encoding="utf-8")
    assert "faulthandler_timeout" not in text and '"fieldkit.method.cistall"' in text


def test_c5_a_shard_whose_tests_all_passed_by_receipt_is_green(capsys):
    """PR 678 run 45107033453: receipts deselected all 95 tests, pytest exited 5 and the shard went red."""
    assert ci.receipt_rc(5, {"tests/test_a.py::test_x"}) == 0
    assert "already passed by receipt" in capsys.readouterr().out


@pytest.mark.parametrize("rc, skip", [(5, set()), (1, {"tests/test_a.py::test_x"}), (2, {"tests/test_a.py::test_x"}),
                                      (0, set())])
def test_c5_other_codes_and_exit_5_without_receipts_are_unchanged(rc, skip):
    assert ci.receipt_rc(rc, skip) == rc


def test_shard_deadline_fires_before_the_github_step_timeout(monkeypatch):
    """2026-12-09: the shard's own deadline (cap 1680 s) came after GitHub's 600 s step timeout, whose kill could not end
    the Windows process tree: shards hung 36-53 min. Our deadline now stays 60 s under the step budget."""
    monkeypatch.setenv("FIELDKIT_STEP_BUDGET_S", "600")
    assert ci.deadline_cap(spent=0) == 540
    assert ci.deadline_cap() <= 540
    monkeypatch.setenv("FIELDKIT_STEP_BUDGET_S", "5400")
    assert ci.deadline_cap(spent=0) == 5340
    monkeypatch.delenv("FIELDKIT_STEP_BUDGET_S")
    assert ci.deadline_cap() == 1680
    import yaml
    wf = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
    for job in ("shard-windows-latest", "shard-ubuntu-latest"):
        assert "timeout-minutes" in wf["jobs"][job], f"{job}: no job-level cap"
        step = next(s for s in wf["jobs"][job]["steps"] if s.get("name") == "the tests covering the change")
        assert "FIELDKIT_STEP_BUDGET_S" in step["env"], f"{job}: the step budget is not passed to ci_tests.py"


def test_time_spent_before_pytest_counts_against_the_step(monkeypatch):
    """2026-12-10 (PR 990): 87 s of reuse reads + 540 s of pytest passed the 600 s step; GitHub's kill came first."""
    monkeypatch.setenv("FIELDKIT_STEP_BUDGET_S", "600")
    assert ci.deadline_cap(spent=87) == 453
    assert ci.deadline_cap(spent=10_000) == 60          # never zero or negative: the tree still gets stopped by us


def test_pr_shards_fail_fast_and_main_and_the_gate_run_every_shard():
    import yaml

    workflow = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
    jobs = workflow["jobs"]
    for name in ("shard-windows-latest", "shard-ubuntu-latest"):
        # true on a pull request or a merge-queue group: one red shard ends the others; main, nightly, tags and a merge batch run all
        assert jobs[name]["strategy"]["fail-fast"] == (
            "${{ contains('pull_request merge_group', github.event_name) && !startsWith(github.head_ref, 'night/batch-') }}")
    assert jobs["test"]["strategy"]["fail-fast"] is False    # the gate must report both OS verdicts


def test_last_test_line_names_where_pytest_was_last_seen(tmp_path):
    """X9 (d): the heartbeat carries the last log line, so a frozen runner still shows which test it stopped on."""
    log = tmp_path / "p.log"
    log.write_bytes(b"tests/a.py::t1 PASSED\n\ntests/b.py::t_hangs \n\n")
    assert ci.last_test_line(log) == "tests/b.py::t_hangs"
    assert ci.last_test_line(tmp_path / "missing.log") == "log unreadable"


def test_a_full_batch_runs_the_whole_suite_and_nothing_else_does(tmp_path, monkeypatch):
    ev = tmp_path / "e.json"
    ev.write_text(json.dumps({"pull_request": {"body": '<!-- fieldkit-batch {"full": true, "tests": ["tests/a.py"]} -->'}}))
    assert ci.batch_full(str(ev), "night/batch-1") is True
    assert ci.batch_full(str(ev), "feat/x") is False                 # only a batch branch is measured on everything
    ev.write_text(json.dumps({"pull_request": {"body": '<!-- fieldkit-batch {"tests": ["tests/a.py"]} -->'}}))
    assert ci.batch_full(str(ev), "night/batch-1") is True           # no "full" key (an older keeper): fail closed
    ev.write_text(json.dumps({"pull_request": {"body": '<!-- fieldkit-batch {"members": [1737], "tests": []} -->'}}))
    assert ci.batch_full(str(ev), "night/batch-1") is True           # 2026-12-15: this body merged with zero tests
    ev.write_text(json.dumps({"pull_request": {"body": '<!-- fieldkit-batch {"full": false, "tests": ["tests/a.py"]} -->'}}))
    assert ci.batch_full(str(ev), "night/batch-1") is False          # only an explicit false narrows a batch
    assert ci.batch_full(str(tmp_path / "missing.json"), "night/batch-1") is True
    ev.write_text(json.dumps({"pull_request": {"body": '<!-- fieldkit-batch {"full": true} -->'}}))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(ev))
    monkeypatch.setenv("GITHUB_HEAD_REF", "night/batch-1")
    tests, why = ci.selection("abc123")
    assert tests is None and "whole suite" in why                    # None = every test file; the member selection is ignored


def test_a_merge_batch_names_every_fault_in_one_round():
    """2026-12-24: the first red shard ended the six beside it and each shard stopped at its first failed test."""
    pr = {"GITHUB_EVENT_NAME": "pull_request"}
    assert ci.stop_after({**pr, "GITHUB_HEAD_REF": "fix/x"}) == ["-x"] and ci.stop_after({"GITHUB_EVENT_NAME": "push"}) == []
    assert ci.stop_after({**pr, "GITHUB_HEAD_REF": "night/batch-20261224-0200"}) == ["--maxfail=20"]


def test_a_green_run_that_lost_a_planned_test_is_red(capsys):
    assert ci.planned_rc(0, {"planned": 3, "not_run": ["tests/test_a.py::test_b"]}) == 1
    assert "1 of 3 planned tests never ran: tests/test_a.py::test_b" in capsys.readouterr().out
    assert ci.planned_rc(0, {"planned": 3, "not_run": []}) == 0 and ci.planned_rc(0, {}) == 0
    assert ci.planned_rc(5, {"not_run": ["x"]}) == 5


def test_the_run_itself_records_what_was_planned_and_never_reached(tmp_path):
    """The real conftest in a real pytest process: -x stops after the first failure, so one planned test is not reached."""
    import subprocess
    conf = (Path(__file__).resolve().parent / "conftest.py").read_text(encoding="utf-8")
    a, b = conf.index("_NODES = {"), conf.index("# ====", conf.index("def pytest_sessionfinish"))
    (tmp_path / "conftest.py").write_text("import json, os, time, pytest\n" + conf[a:b], encoding="utf-8")
    (tmp_path / "test_x.py").write_text("def test_1():\n    assert 0\ndef test_2():\n    pass\n", encoding="utf-8")
    out = tmp_path / "nodes.json"
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "test_x.py"], cwd=tmp_path,
                   env={**{k: v for k, v in os.environ.items() if k != "PYTEST_XDIST_WORKER"}, "FIELDKIT_NODES_OUT": str(out)}, capture_output=True, timeout=120)
    rec = json.loads(out.read_text(encoding="utf-8"))
    assert rec["planned"] == 2 and rec["not_run"] == ["test_x.py::test_2"]


def test_leftover_processes_names_a_child_that_outlived_its_parent(tmp_path):
    """G17.26: a pytest-looking process begun after `since` is a leftover; before it, or this very process, is not."""
    import subprocess, sys, time

    import psutil
    since = psutil.Process().create_time()      # the same clock as the child's: on Linux time.time() can be 1 s ahead of it
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)  # pytest-leak"])
    try:
        time.sleep(0.5)
        assert any(str(child.pid) == line.split()[0] for line in ci.leftover_processes(since, root=str(tmp_path)))
        assert ci.leftover_processes(time.time() + 60, root=str(tmp_path)) == []
    finally:
        child.kill()
        child.wait()


def test_a_pull_request_is_compared_with_the_main_it_is_tested_with(tmp_path):
    """PR 2872, 2026-12-23: the event's base was main of 22:09, the checked-out merge commit held main of 22:34. All that
    main gained between counted as the pull request's own: a row check refused it for a commit already on main, and the
    selection ran the tests of 64 other pull requests."""
    import shutil
    import yaml
    text = (Path(__file__).resolve().parents[1] / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    assert "pull_request.base.sha" not in text
    jobs = yaml.safe_load(text)["jobs"]
    said = [next(s for s in jobs[j]["steps"] if "PR_BASE=" in s.get("run", "")) for j in ("coverage", "selection")]
    assert said[0] == said[1] and all("PR_BASE" not in (s.get("env") or {}) for j in jobs.values() for s in j.get("steps", []))
    if os.name == "nt" or not shutil.which("sh"):
        return                                        # the step runs on Linux only

    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(tmp_path), *a],
                              check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "the event's base")
    git("branch", "pr")
    git("commit", "-q", "--allow-empty", "-m", "main moved on")
    moved = git("rev-parse", "HEAD")
    git("switch", "-q", "pr")
    git("commit", "-q", "--allow-empty", "-m", "the pull request")
    git("switch", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "merge", "pr")
    for event, want in (("pull_request", moved), ("merge_group", "group")):
        env = {**os.environ, "GITHUB_EVENT_NAME": event, "GITHUB_ENV": str(tmp_path / event), "GROUP_BASE": "group"}
        subprocess.run(["sh", "-c", said[0]["run"]], cwd=tmp_path, env=env, check=True)
        assert (tmp_path / event).read_text().strip() == f"PR_BASE={want}"


def test_g19_54_scoped_inputs_read_the_tree_once_not_one_git_run_per_path(monkeypatch):
    proof = _file_proof()
    calls = []
    listing = ("100644 blob aaa\ta.py\x00040000 tree bbb\tsub\x00100644 blob ccc\tsub/b.py\x00"
               "100644 blob ddd\tt1.py\x00100644 blob eee\tt2.py\x00")

    def fake(*args, **kw):
        calls.append(args)
        return listing.strip()
    monkeypatch.setattr(proof, "command", fake)
    proof.head_entries.cache_clear()
    declarations = {"t1.py": ["a.py", "sub"], "t2.py": ["sub/b.py"]}
    monkeypatch.setattr(proof, "COMMON_INPUTS", ())
    got = proof.scoped_inputs(["t1.py", "t2.py"], declarations)
    again = proof.scoped_inputs(["t1.py"], declarations)
    assert len(calls) == 1 and calls[0][:3] == ("git", "ls-tree", "-r")
    assert proof.head_entry("sub") == "040000 tree bbb\tsub" and proof.head_entry("nope") == ""
    assert set(got) == {"t1.py", "t2.py"} and set(again) == {"t1.py"}
    proof.head_entries.cache_clear()


def test_g19_305_a_missing_receipt_and_an_unreadable_log_are_named(tmp_path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("ci_file_proof_g305", Path(__file__).resolve().parents[1] / ".github" / "ci_file_proof.py")
    fp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fp)
    assert ci.last_test_line(tmp_path / "gone.log") == "log unreadable"
    (tmp_path / "r.json").write_text("{}", encoding="utf-8")
    assert fp.salvage(tmp_path / "r.json", tmp_path / "n", tmp_path / "c") == "receipt exists"
    monkeypatch.setattr(fp, "context", lambda: "")
    out = fp.salvage(tmp_path / "none.json", tmp_path / "n", tmp_path / "c")
    assert out is None and "no receipt" in fp._said(out)
    assert "nothing passed" in fp._said("")
    from fieldkit.method import strikes
    import fieldkit.lifecycle.models as models

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(models, "record_attempt", boom)
    strikes._attempt("b", "j", True)
    assert "attempt ledger write failed" in capsys.readouterr().err
