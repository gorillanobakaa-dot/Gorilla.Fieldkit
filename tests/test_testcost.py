"""fieldkit testcost: a passed tree is never re-tested, the plan maps changes to tests, nothing weakens by default."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit import testcost

ROOT = Path(__file__).resolve().parents[1]


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_TESTCOST_DIR", str(tmp_path / "state"))
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q")
    git(r, "config", "user.email", "t@t")
    git(r, "config", "user.name", "t")
    (r / "fieldkit" / "a").mkdir(parents=True)
    (r / "fieldkit" / "__init__.py").write_text("")
    (r / "fieldkit" / "a" / "__init__.py").write_text("")
    (r / "fieldkit" / "a" / "b.py").write_text("X = 1\n")
    (r / "fieldkit" / "lonely.py").write_text("Y = 2\n")
    (r / "tests").mkdir()
    (r / "tests" / "test_b.py").write_text("from fieldkit.a import b\n\ndef test_b():\n    assert b.X == 1\n")
    (r / "tests" / "test_other.py").write_text("import fieldkit\n\ndef test_o():\n    assert True\n")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


def test_the_key_is_the_tree_the_tests_see_and_leaves_the_index_alone(repo):
    k1 = testcost.tree_key(repo)
    assert k1 == testcost.tree_key(repo)
    (repo / "new.txt").write_text("untracked counts: the tests can read it")
    k2 = testcost.tree_key(repo)
    assert k2 != k1
    assert git(repo, "status", "--porcelain") == "?? new.txt\n"   # the real index did not take the file


def test_only_a_pass_on_the_same_tree_lets_a_check_skip(repo):
    k = testcost.tree_key(repo)
    assert testcost.seen("full-suite", k) is None
    testcost.record("full-suite", "fail", 600, k)
    assert testcost.seen("full-suite", k) is None
    testcost.record("full-suite", "pass", 600, "some-other-tree")
    assert testcost.seen("full-suite", k) is None
    testcost.record("full-suite", "pass", 590, k)
    assert testcost.seen("full-suite", k)["seconds"] == 590
    assert testcost.seen("full-suite", "") is None


def test_the_budget_is_the_median_of_passes_and_needs_three(repo):
    for s in (100, 300):
        testcost.record("pipeline", "pass", s)
    testcost.record("pipeline", "fail", 9999)
    assert testcost.budget("pipeline") is None
    testcost.record("pipeline", "pass", 200)
    assert testcost.budget("pipeline") == 200


def test_every_gate_tier_is_off_unless_the_owner_set_it_true(tmp_path, monkeypatch):
    monkeypatch.setattr(testcost, "ROOT", tmp_path)
    assert not any(testcost.flags().values())
    (tmp_path / "fieldkit.local.json").write_text(json.dumps(
        {"testcost": {"docs_only_privacy_only": True, "leak_gate_once_per_release": "yes"}}))
    f = testcost.flags()
    assert f["docs_only_privacy_only"] is True
    assert f["leak_gate_once_per_release"] is False      # only a real True counts


def test_documentation_only_means_no_test_can_read_it():
    assert testcost.is_docs_only(["README.md", "docs/guide.md", "Changelogs/x.txt"])
    assert not testcost.is_docs_only(["skills/fieldkit-hog/SKILL.md"])    # skill tests read skills
    assert not testcost.is_docs_only(["README.md", "fieldkit/a/b.py"])
    assert not testcost.is_docs_only(["docs/groups.yaml"])
    assert not testcost.is_docs_only([])


def test_the_plan_maps_a_module_to_the_tests_that_import_it(repo):
    pl = testcost.plan(repo, paths=["fieldkit/a/b.py"])
    assert [Path(t).name for t in pl["tests"]] == ["test_b.py"]          # `import fieldkit` alone covers nothing
    pl = testcost.plan(repo, paths=["fieldkit/lonely.py"])
    assert pl["tests"] == [] and pl["unmapped"] == ["fieldkit/lonely.py"]
    pl = testcost.plan(repo, paths=["tests/test_other.py", "README.md"])
    assert [Path(t).name for t in pl["tests"]] == ["test_other.py"] and pl["unmapped"] == []


def test_a_deleted_file_that_no_test_names_is_not_called_untested(repo):
    # G18.57 (2026-12-23): `fieldkit/testsplit.py` was deleted together with its test and the push gate "unmapped"
    # refused the push: a file that no longer exists was "covered by no test". A dead file could never be removed.
    (repo / "fieldkit" / "lonely.py").unlink()
    pl = testcost.plan(repo, paths=["fieldkit/lonely.py"])
    assert pl["tests"] == [] and pl["unmapped"] == []
    (repo / "fieldkit" / "lonely.py").write_text("Y = 2\n")               # the same file, present: still untested
    assert testcost.plan(repo, paths=["fieldkit/lonely.py"])["unmapped"] == ["fieldkit/lonely.py"]


def test_hook_asks_testcost_once_for_key_seen_and_staged():
    # G19.519 step 3 (2026-12-29): the key, the full-suite pass on it and the covering tests are ONE start
    # (`testcost hookstate`), not three. The key is still the tree the tests see (passed_files reads it).
    hook = (ROOT / "hooks" / "pre-commit").read_text(encoding="utf-8")
    assert hook.count("-m fieldkit.testcost hookstate") == 1
    assert hook.index("-m fieldkit.testcost hookstate") < hook.index('"$SEEN" = 1')
    for old in ("-m fieldkit.testcost key", "fieldkit.testcost staged", "fieldkit.testcost seen"):
        assert old not in hook, old
    assert "-m fieldkit.method.hookrun tail" in hook      # the privacy scan runs inside this one program
    hookrun = (ROOT / "fieldkit" / "method" / "hookrun.py").read_text(encoding="utf-8")
    assert '_cli("privacy", "scan", ".", "--git")' in hookrun


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_the_hook_does_not_run_the_suite_twice_on_the_same_tree(repo, tmp_path):
    """The case the cache exists for: a commit refused AFTER the suite (privacy scan, a message typo) is tried again on
    the same tree. Whether the commit itself goes through depends on the scan, so only the log is asserted."""
    hooks = repo / "hooks"
    hooks.mkdir()
    shutil.copy2(ROOT / "hooks" / "pre-commit", hooks / "pre-commit")   # copy2 keeps the mode: Linux git skips a
    os.chmod(hooks / "pre-commit", 0o755)                                # hook that is not executable
    git(repo, "config", "core.hooksPath", "hooks")
    # the repo's own stand-in package must not shadow the real fieldkit the hook calls
    shutil.rmtree(repo / "fieldkit")
    (repo / "tests" / "test_b.py").unlink()
    # like the real repo: bytecode the suite writes is ignored (CI 2026-10-26: without it the second attempt saw new
    # __pycache__ files, a different tree, and on Windows the privacy scan read paths inside the .pyc files)
    (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n")
    git(repo, "add", "-A")
    env = dict(os.environ, PYTHONPATH=str(ROOT), FIELDKIT_TESTCOST_DIR=str(tmp_path / "state"),
               VIRTUAL_ENV=str(Path(sys.executable).parent.parent), PYTEST_ADDOPTS="", FIELDKIT_PREFLIGHT="0",
               PYTHONDONTWRITEBYTECODE="1", FIELDKIT_FULL_SUITE="1")   # the full-suite cache (affected: own test)
    outs = []
    for _ in range(2):
        r = subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", "one"], env=env,
                           capture_output=True, text=True)
        outs.append(r.stdout + r.stderr)
        if r.returncode == 0:      # it went through: undo it, so the second attempt sees the same tree again
            git(repo, "reset", "-q", "--soft", "HEAD~1") if git(repo, "rev-list", "--count", "HEAD").strip() != "1"                 else None
    log = tmp_path / "state" / "runs.jsonl"
    assert log.exists(), "the hook never ran: " + " | ".join(outs)
    runs = [json.loads(x) for x in log.read_text().splitlines()]
    assert [x["status"] for x in runs if x["check"] == "full-suite"] == ["pass", "skipped"], outs
    assert "passed on this exact tree" in outs[1]


def test_the_run_guard_gets_the_budget_line_and_never_a_stop(repo):
    assert testcost.preflight_check({"label": "pre-commit", "kind": "test"}) == ("ok", "")
    for s in (500, 600, 700):
        testcost.record("pre-commit", "pass", s)
    st, line = testcost.preflight_check({"label": "pre-commit", "kind": "test"})
    assert st == "ok" and "10.0 min" in line
    from fieldkit.core import preflight
    assert "fieldkit.testcost:preflight_check" in preflight.STEPS


def test_run_fast_does_not_repeat_the_same_tests_on_the_same_tree(repo, monkeypatch, capsys):
    (repo / "fieldkit" / "a" / "b.py").write_text("X = 1\n# edit\n")
    calls = []
    monkeypatch.setattr(testcost.subprocess, "call", lambda cmd, **kw: calls.append(cmd) or 0)
    assert testcost.main(["run", "--fast", "--base", "HEAD", "--repo", str(repo)]) == 0
    assert testcost.main(["run", "--fast", "--base", "HEAD", "--repo", str(repo)]) == 0
    assert len(calls) == 1, "the second run on the identical tree must be skipped"
    assert "not run again" in capsys.readouterr().out
    (repo / "fieldkit" / "a" / "b.py").write_text("X = 1\n# edit 2\n")      # a changed tree runs again
    assert testcost.main(["run", "--fast", "--base", "HEAD", "--repo", str(repo)]) == 0
    assert len(calls) == 2


VERSION_BUMP = ["-version = \"0.6.0\"", "+version = \"0.6.1\""]


def _plan(paths, diffs):
    return testcost.plan(".", paths=paths, diff_lines=lambda p: diffs.get(p, []))


def test_a_version_only_diff_is_no_code_and_selects_nothing():
    pl = _plan(["pyproject.toml", "fieldkit/__init__.py"],
               {"pyproject.toml": VERSION_BUMP, "fieldkit/__init__.py": ["-__version__ = \"0.6.0\"", "+__version__ = \"0.6.1\""]})
    assert pl["no_code"] and pl["tests"] == [] and pl["unmapped"] == []


def test_a_version_file_with_another_changed_line_is_code():
    pl = _plan(["pyproject.toml"], {"pyproject.toml": VERSION_BUMP + ["+name = \"x\""]})
    assert not pl["no_code"] and (pl["tests"] or pl["unmapped"])


def test_a_version_file_with_no_readable_diff_is_code():
    assert not _plan(["pyproject.toml"], {})["no_code"]


def test_a_file_that_is_not_a_version_file_is_never_version_only():
    assert not _plan(["fieldkit/testcost.py"], {"fieldkit/testcost.py": VERSION_BUMP})["no_code"]


def test_docs_state_and_version_together_are_no_code_but_one_code_file_is_not():
    quiet = "docs/a-page-no-" + "test-names.md"          # in two pieces: written whole, this file would name it
    paths = [quiet, "state/coordination/PLAN.md", "pyproject.toml"]
    assert _plan(paths, {"pyproject.toml": VERSION_BUMP})["no_code"]
    assert not _plan(paths + ["fieldkit/testcost.py"], {"pyproject.toml": VERSION_BUMP})["no_code"]


def test_a_document_a_test_reads_runs_that_test(tmp_path):
    """main red 2026-12-22, the third time since 2026-12: AGENTS.md grew past its budget. Documentation selected no
    test at all, so the one test that reads AGENTS.md never ran before the merge."""
    r = _repo(tmp_path, {"tests/test_rules.py": 'TEXT = (ROOT / "AGENTS.md").read_text()\n',
                         "tests/test_other.py": "x = 1  # MYAGENTS.md, AGENTS.mdx and README.md are other names\n",
                         "tests/test_mapped.py": "y = 1\n",
                         "AGENTS.md": "# rules\n", "README.md": "# front page\n",
                         "docs/guide.md": "# no test reads this\n", "docs/PLAN.md": "# plan\n"},
              testmap='- {glob: "docs/PLAN.md", tests: [tests/test_mapped.py]}\n')
    plan = lambda p: testcost.plan(r, paths=[p], diff_lines=lambda q: [])
    pl = plan("AGENTS.md")
    assert [Path(t).name for t in pl["tests"]] == ["test_rules.py"]
    assert not pl["docs_only"] and not pl["no_code"]             # CI reads either of these two as "run nothing"
    quiet = plan("docs/guide.md")
    assert quiet["tests"] == [] and quiet["docs_only"] and quiet["no_code"] and quiet["unmapped"] == []
    mapped = plan("docs/PLAN.md")                                # a map row counts for a document too
    assert [Path(t).name for t in mapped["tests"]] == ["test_mapped.py"] and not mapped["no_code"]
    shared = plan("README.md")                                   # a name every tree has says nothing about this file
    assert shared["tests"] == [] and shared["docs_only"]


def test_the_real_agents_md_runs_its_budget_test():
    pl = testcost.plan(ROOT, paths=["AGENTS.md"], diff_lines=lambda q: [])
    assert "test_rules_song.py" in {Path(t).name for t in pl["tests"]}
    assert not pl["docs_only"] and not pl["no_code"]


def test_only_the_named_version_files_can_be_version_only():
    assert testcost.is_version_only("pyproject.toml", VERSION_BUMP)
    assert not testcost.is_version_only("setup.cfg", VERSION_BUMP)


def test_a_file_under_state_selects_no_test_whatever_its_suffix():
    pl = _plan(["state/coordination/run.py"], {})
    assert pl["no_code"] and pl["tests"] == [] and pl["unmapped"] == []


def _hub_repo(repo, n):
    """n tests that each import fieldkit.a.b (a direct cover), n more that only name it in a string (a fan-out)."""
    for k in range(n):
        (repo / "tests" / f"test_d{k:02d}.py").write_text("from fieldkit.a import b\n\ndef test_x():\n    assert b.X\n")
        (repo / "tests" / f"test_w{k:02d}.py").write_text("def test_x():\n    assert 'lonely.py'\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tests")


def test_a_hub_change_runs_at_most_the_budget_here_and_defers_the_rest(repo, capsys):
    """I-19: 231-347 test files on a hub change waited 1-3 h in the hook. Now: the direct covers inside the YAML budget
    run here; every other selected test is listed as deferred to CI, none dropped."""
    _hub_repo(repo, 60)
    (repo / "fieldkit" / "a" / "b.py").write_text("X = 3\n")
    git(repo, "add", "-A")
    assert testcost.main(["staged", "--repo", str(repo)]) == 0
    cap = capsys.readouterr()
    local = cap.out.split()
    assert 0 < len(local) <= 40 and "tests/test_b.py" in local, cap
    assert all(("test_d" in t or t.endswith("test_b.py")) for t in local)        # direct covers only
    assert "deferred to CI" in cap.err, cap
    assert "deferred" in {r["check"] for r in testcost._read("runs.jsonl")}      # journaled


def test_the_budget_comes_from_the_yaml_policy(repo, capsys):
    _hub_repo(repo, 10)
    (repo / "fieldkit").mkdir(exist_ok=True)
    (repo / "fieldkit" / "testcost_policy.yaml").write_text("local: {max_files: 4, budget_seconds: 120, est_seconds_per_file: 3}\n")
    (repo / "fieldkit" / "a" / "b.py").write_text("X = 3\n")
    git(repo, "add", "-A")
    assert testcost.main(["staged", "--repo", str(repo)]) == 0
    assert len(capsys.readouterr().out.split()) == 4
    assert testcost.local_policy(repo)["max_files"] == 4
    assert testcost.local_policy(repo / "nowhere") == testcost.POLICY_DEFAULT


def test_the_time_budget_alone_also_caps_the_list(repo, capsys):
    _hub_repo(repo, 10)
    (repo / "fieldkit" / "testcost_policy.yaml").write_text("local: {max_files: 40, budget_seconds: 9, est_seconds_per_file: 3}\n")
    (repo / "fieldkit" / "a" / "b.py").write_text("X = 3\n")
    git(repo, "add", "-A")
    testcost.main(["staged", "--repo", str(repo)])
    assert len(capsys.readouterr().out.split()) == 3


def test_a_test_that_passed_on_this_tree_is_skipped_and_the_rest_still_runs(repo, capsys):
    (repo / "fieldkit" / "a" / "b.py").write_text("X = 3\n")
    git(repo, "add", "-A")
    key = testcost.tree_key(repo)
    assert testcost.main(["staged", "--repo", str(repo)]) == 0
    assert capsys.readouterr().out.split() == ["tests/test_b.py"]
    testcost.record_files(key, ["tests/test_b.py"])
    assert testcost.main(["staged", "--repo", str(repo)]) == 0
    cap = capsys.readouterr()
    assert cap.out == "" and "already passed on this exact tree" in cap.err, cap
    (repo / "fieldkit" / "a" / "b.py").write_text("X = 4\n")     # another tree: the pass no longer counts
    git(repo, "add", "-A")
    testcost.main(["staged", "--repo", str(repo)])
    assert capsys.readouterr().out.split() == ["tests/test_b.py"]


def test_a_changed_test_file_runs_first_and_a_name_match_is_deferred_not_run(repo, capsys):
    (repo / "fieldkit" / "lonely.py").write_text("Y = 3\n")          # no test imports it: the name match is not direct
    (repo / "tests" / "test_named.py").write_text("def test_n():\n    assert 'lonely.py'\n")
    git(repo, "add", "-A")
    pl = testcost.plan(repo, paths=testcost.staged_files(repo))
    assert pl["direct"] == [str(repo / "tests" / "test_named.py")]    # only the staged test itself is direct
    sel = testcost.select_local(pl, testcost.POLICY_DEFAULT, repo=repo)
    assert sel["local"] == ["tests/test_named.py"]


# ---- every tracked file has covering tests (2026-11-02: 267 unmapped files sent 17 of 38 PR runs to the whole suite)
def _repo(tmp_path, files, testmap=None):
    r = tmp_path / "r"
    for rel, text in files.items():
        f = r / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    if testmap is not None:
        (r / "tests").mkdir(parents=True, exist_ok=True)
        (r / "tests" / "testmap.yaml").write_text(testmap, encoding="utf-8")
    return r


def test_a_testmap_glob_selects_its_tests_and_an_empty_list_is_a_declaration(tmp_path):
    r = _repo(tmp_path, {"tests/test_pins.py": "x = 1\n", "releases/pin.yaml": "a: 1\n", "docs/f/n.yaml": "b\n"},
              "- {glob: 'releases/*.yaml', tests: [tests/test_pins.py]}\n- {glob: 'docs/f/*.yaml', tests: [], why: w}\n")
    pl = testcost.plan(r, paths=["releases/pin.yaml", "docs/f/n.yaml"], diff_lines=lambda q: [])
    assert pl["unmapped"] == [] and [Path(t).name for t in pl["tests"]] == ["test_pins.py"]


def test_a_testmap_row_never_hides_the_test_that_names_the_file(tmp_path):
    """PR 2290, 2026-12-22: the row for rust/x/** hid the one test that reads the map; its old pass was reused."""
    r = _repo(tmp_path, {"tests/test_row.py": "x = 1\n", "tests/test_reader.py": "p = CRATE / 'parity.yaml'\n",
                         "tests/test_far.py": "p = 'my-parity.yaml'\n", "tests/test_common.py": "p = 'main.rs'\n",
                         "rust/x/parity.yaml": "a: 1\n", "rust/x/src/main.rs": "fn main(){}\n"},
              "- {glob: 'rust/x/**', tests: [tests/test_row.py]}\n")
    pl = testcost.plan(r, paths=["rust/x/parity.yaml"], diff_lines=lambda q: [])
    assert sorted(Path(t).name for t in pl["tests"]) == ["test_reader.py", "test_row.py"]
    pl = testcost.plan(r, paths=["rust/x/src/main.rs"], diff_lines=lambda q: [])
    assert [Path(t).name for t in pl["tests"]] == ["test_row.py"]           # a shared name says nothing


def test_the_real_map_sends_the_rust_parity_map_to_its_test():
    root = Path(__file__).resolve().parents[1]
    pl = testcost.plan(root, paths=["rust/gorilla-audit/parity.yaml"], diff_lines=lambda q: [])
    assert "test_session_parity.py" in {Path(t).name for t in pl["tests"]}


def test_an_also_row_adds_its_tests_and_the_file_keeps_its_own(tmp_path):
    r = _repo(tmp_path, {"tests/test_rationale.py": "x = 1\n", "tests/test_queue.py": "q = 'queue.yaml'\n",
                         "tests/test_other.py": "y = 1\n", "fieldkit/desk/rationale/queue.yaml": "a: 1\n"},
              "- {glob: 'fieldkit/desk/rationale/*.yaml', tests: [tests/test_rationale.py], also: true}\n")
    pl = testcost.plan(r, paths=["fieldkit/desk/rationale/queue.yaml"], diff_lines=lambda q: [])
    # the card rules run, and the test that names the card still runs too: added, never instead
    assert pl["unmapped"] == [] and sorted(Path(t).name for t in pl["tests"]) == ["test_queue.py", "test_rationale.py"]


def test_the_real_map_sends_every_card_change_to_the_card_rules():
    root = Path(__file__).resolve().parents[1]
    also = testcost.testmap_also(root)
    assert any(testcost._glob_match("fieldkit/desk/rationale/ci.yaml", g) and "tests/test_rationale.py" in ts
               for g, ts in also)


def test_the_real_map_sends_the_failure_reader_to_the_summary_readers_test():
    """Main red 2026-12-23: tests/test_ghpr.py reads logs through the failure reader and names no module of it."""
    also = testcost.testmap_also(Path(__file__).resolve().parents[1])
    for changed in ("fieldkit/build/triage.py", "fieldkit/build/signatures/ci-gates.yaml"):
        assert any(testcost._glob_match(changed, g) and "tests/test_ghpr.py" in ts for g, ts in also), changed


def test_the_real_map_runs_the_repository_wide_lints_for_any_new_module():
    root = Path(__file__).resolve().parents[1]
    picked = {t for g, ts in testcost.testmap_also(root) if testcost._glob_match("fieldkit/zero/brand_new.py", g) for t in ts}
    assert {"tests/test_counsel.py", "tests/test_next_lines.py", "tests/test_onestart.py"} <= picked
    left_out = [n for n in _package_scans(root / "tests") if n not in picked]
    assert left_out == [], ("these read every module, so any code change can break them: add them to the `fieldkit/*.py` row of "
                            f"tests/testmap.yaml (a slow file: move the scan to tests/test_package_wide_scans.py): {left_out}")


def _package_scans(folder):
    """The test files that read every module of the package."""
    import re
    scan = re.compile(r"""rglob\(["']\*\.py["']\)|["']ls-files["'][^\n]*["']\*\.py["']|def test_the_real_tree_passes\(\)"""
                      r"""|def test_repo_has_no_\w+\(\)|glob\(["']fieldkit/\*\*/\*\.py["']\)""")
    only_text = {"test_loop_gate.py", "test_testcost.py"}      # the words stand in their sample code, they read no tree
    return [f"tests/{p.name}" for p in sorted(folder.glob("test_*.py"))
            if p.name not in only_text and scan.search(p.read_text(encoding="utf-8", errors="replace"))]


def _folder_scans(folder):
    """The test files that read every Python file of one folder (`.glob("*.py")`)."""
    import re
    scan = re.compile(r"""\.glob\(["']\*\.py["']\)""")
    return [f"tests/{p.name}" for p in sorted(folder.glob("test_*.py"))
            if p.name != "test_testcost.py" and scan.search(p.read_text(encoding="utf-8", errors="replace"))]


def _test_file_scans(folder):
    """The test files that read every test file (`glob("test_*.py")`, `rglob("test_*.py")`)."""
    import re
    scan = re.compile(r"""glob\(["']test_\*\.py["']\)""")
    return [f"tests/{p.name}" for p in sorted(folder.glob("test_*.py"))
            if scan.search(p.read_text(encoding="utf-8", errors="replace"))]


def test_a_check_that_reads_every_test_file_runs_for_any_changed_test():
    """main red 2026-12-22 23:23 (PR 2482 and the list of short waits) and 2026-12-23 00:00 (PR 2534 and the list of scan
    tests): a pull request that added or changed a test file ran that file only; the checks that count across every test
    file ran elsewhere, on a tree without it. Each such check is in the `tests/test_*.py` row, and the row is used."""
    root = Path(__file__).resolve().parents[1]
    picked = {t for g, ts in testcost.testmap_also(root) if testcost._glob_match("tests/test_brand_new.py", g) for t in ts}
    assert {"tests/test_slow_first_sign.py", "tests/test_testcost.py"} <= picked
    left_out = [n for n in _test_file_scans(root / "tests") if n not in picked]
    assert left_out == [], ("these read every test file, so any new test can break them: add them to the "
                            f"`tests/test_*.py` row of tests/testmap.yaml: {left_out}")


def test_a_changed_test_file_also_runs_the_checks_named_for_test_files(tmp_path):
    r = _repo(tmp_path, {"fieldkit/a.py": "x = 1\n", "tests/test_new.py": "y = 1\n", "tests/test_counts.py": "z = 1\n",
                         "tests/test_far.py": "w = 1\n"},
              "- {glob: 'tests/test_*.py', tests: [tests/test_counts.py], also: true}\n")
    pl = testcost.plan(r, paths=["tests/test_new.py"], diff_lines=lambda q: [])
    assert sorted(Path(t).name for t in pl["tests"]) == ["test_counts.py", "test_new.py"] and pl["unmapped"] == []


def test_a_test_that_reads_a_whole_folder_runs_for_a_change_in_that_folder():
    """main red 2026-12-22 (PR 2457, lifecycle/tune.py): tests/test_procs.py reads five folders for a background start with
    no record; the pull request changed one of them and ran other tests only. A test that imports one file of a folder is
    not selected for its neighbours, so each such test needs a row naming the folders it reads."""
    root = Path(__file__).resolve().parents[1]
    named = {t for g, ts in [*testcost.testmap(root), *testcost.testmap_also(root)] for t in ts}
    left_out = [n for n in _folder_scans(root / "tests") if n not in named]
    assert left_out == [], ("these read every file of a folder: give each a row in tests/testmap.yaml for that folder "
                            f"(`also: true`), or a change next door reaches main unchecked: {left_out}")
    picked = {t for g, ts in testcost.testmap_also(root) if testcost._glob_match("fieldkit/lifecycle/brand_new.py", g) for t in ts}
    assert {"tests/test_procs.py", "tests/test_jobmodel.py"} <= picked


def test_a_code_change_runs_the_printed_command_check():
    """main red 2026-12-22 (82a9bdae): a PR printed `fieldkit master`, a verb that does not exist; the check that
    catches it reads every module through cmdtree, so the rglob scan below never listed it."""
    root = Path(__file__).resolve().parents[1]
    picked = {t for g, ts in testcost.testmap_also(root) if testcost._glob_match("fieldkit/lifecycle/brieflint.py", g)
              for t in ts}
    assert "tests/test_command_strings.py" in picked


def test_a_code_change_runs_the_scan_of_what_the_hook_starts():
    """main red 2026-12-23 01:11 (run 51215873853): PR 2522 took a program start out of core/heldfile.py; its line in
    fieldkit/hog/churn_allow.yaml became stale. The scan walks every module the hook reaches (hog/churn.py, no rglob in
    the test), so the list of scan tests never named it and the pull request did not run it."""
    root = Path(__file__).resolve().parents[1]
    picked = {t for g, ts in testcost.testmap_also(root) if testcost._glob_match("fieldkit/core/heldfile.py", g) for t in ts}
    assert "tests/test_hog_churn.py" in picked


def test_a_search_source_change_checks_the_ready_programs():
    """main red 2026-12-22 (run 51101815917): the Rust source changed, the shipped programs did not."""
    root = Path(__file__).resolve().parents[1]
    picked = {t for g, ts in testcost.testmap(root) if testcost._glob_match("rust/fieldkit-find/src/main.rs", g)
              for t in ts}
    assert "tests/test_desk_findbin.py" in picked


def test_a_signature_change_checks_the_commands_it_names():
    """main red 2026-12-22 (run 51113479403): a fix text named a command that does not exist, and the PR never ran the check."""
    root = Path(__file__).resolve().parents[1]
    picked = {t for g, ts in testcost.testmap_also(root)
              if testcost._glob_match("fieldkit/build/signatures/ci-gates.yaml", g) for t in ts}
    assert "tests/test_signature_commands.py" in picked


def test_a_new_package_wide_check_is_noticed(tmp_path):
    (tmp_path / "test_new.py").write_text('for f in ROOT.rglob("*.py"):\n    pass\n', encoding="utf-8")
    (tmp_path / "test_git.py").write_text('run(["git", "ls-files", "-z", "*.py"])\n', encoding="utf-8")
    (tmp_path / "test_other.py").write_text('for f in ROOT.glob("*.yaml"):\n    pass\n', encoding="utf-8")
    (tmp_path / "test_tree.py").write_text('def test_the_real_tree_passes():\n    assert gate.check() == []\n', encoding="utf-8")
    (tmp_path / "test_deep.py").write_text('files = [*ROOT.glob("fieldkit/**/*.py")]\n', encoding="utf-8")
    (tmp_path / "test_one_folder.py").write_text('for f in (ROOT / "fieldkit" / "zero").glob("*.py"):\n    pass\n', encoding="utf-8")
    assert _package_scans(tmp_path) == ["tests/test_deep.py", "tests/test_git.py", "tests/test_new.py", "tests/test_tree.py"]
    assert _folder_scans(tmp_path) == ["tests/test_one_folder.py"]


def test_a_data_file_in_a_package_selects_the_package_tests_not_the_whole_suite(tmp_path):
    r = _repo(tmp_path, {"tests/test_em.py": "from fieldkit.emerge import recipe\n",
                         "tests/test_other.py": "from fieldkit import zzz\n",
                         "fieldkit/emerge/recipes/gorilla-size.yaml": "s: 1\n"})
    pl = testcost.plan(r, paths=["fieldkit/emerge/recipes/gorilla-size.yaml"], diff_lines=lambda q: [])
    assert pl["unmapped"] == [] and [Path(t).name for t in pl["tests"]] == ["test_em.py"]


def test_a_mutation_plan_selects_the_test_it_mutates(tmp_path):
    r = _repo(tmp_path, {"tests/test_train.py": "x = 1\n", "tests/test_b.py": "y = 1\n",
                         "tests/train_mutations.yaml": "- file: a\n"})
    pl = testcost.plan(r, paths=["tests/train_mutations.yaml"], diff_lines=lambda q: [])
    assert pl["unmapped"] == [] and [Path(t).name for t in pl["tests"]] == ["test_train.py"]


def test_tests_in_subfolders_are_found(tmp_path):
    r = _repo(tmp_path, {"tests/capture/test_capture.py": "from fieldkit.capture import cli\n",
                         "fieldkit/capture/cli.py": "x = 1\n"})
    pl = testcost.plan(r, paths=["fieldkit/capture/cli.py"], diff_lines=lambda q: [])
    assert [Path(t).name for t in pl["tests"]] == ["test_capture.py"]


def test_unmapped_command_exits_3_and_names_the_file(tmp_path, capsys):
    r = _repo(tmp_path, {"tests/test_a.py": "x = 1\n", "orphan.cfg": "z\n"})
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    subprocess.run(["git", "-C", str(r), "add", "-A"], check=True)
    assert testcost.main(["unmapped", "--repo", str(r), "--all"]) == 3
    assert "unmapped orphan.cfg" in capsys.readouterr().out


def test_this_repository_has_no_unmapped_file():
    """The guard: a new file with no covering test fails here (and in CI) instead of silently running the whole
    suite on every pull request that touches it."""
    root = Path(__file__).resolve().parents[1]
    files = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True).stdout.split()
    if not files:
        pytest.skip("not a git checkout")
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request":
        # W3: incremental on a pull request (the full-tree plan was the slowest test in the suite and re-redded PRs);
        # the whole tree is still checked after the merge and every night.
        base = os.environ.get("GITHUB_BASE_REF") or "main"
        diff = subprocess.run(["git", "-C", str(root), "diff", "--name-only", f"origin/{base}...HEAD"],
                              capture_output=True, text=True)
        if diff.returncode == 0:
            changed = set(diff.stdout.split())
            files = [f for f in files if f in changed]
    u = testcost.plan(root, paths=files, diff_lines=lambda q: [])["unmapped"]
    assert u == [], "map these in tests/testmap.yaml or give them a test: " + ", ".join(u)


def _registry_repo(tmp_path):
    r = tmp_path / "reg"
    (r / "fieldkit" / "desk").mkdir(parents=True)
    (r / "fieldkit" / "alpha").mkdir()
    (r / "tests").mkdir()
    (r / "fieldkit" / "__init__.py").write_text("")
    (r / "fieldkit" / "alpha" / "__init__.py").write_text("")
    (r / "fieldkit" / "beta.py").write_text("")
    (r / "fieldkit" / "cli.py").write_text("x = 1\n")
    (r / "fieldkit" / "desk" / "tools.yaml").write_text(
        "tools:\n- id: alpha\n  path: ${FIELDKIT}/fieldkit/alpha\n  test: [pytest, tests/test_alpha.py]\n"
        "- id: gamma\n  path: ${FIELDKIT}/fieldkit/gamma.py\n  test: null\n")
    (r / "tests" / "test_alpha.py").write_text("import fieldkit.alpha\nimport fieldkit.cli\n")
    (r / "tests" / "test_beta.py").write_text("import fieldkit.beta\nimport fieldkit.cli\nimport fieldkit.desk\n")
    (r / "tests" / "test_cards.py").write_text("import fieldkit.cli\n")   # an integrity test
    (r / "tests" / "test_noise.py").write_text("import fieldkit.cli\nimport fieldkit.desk\n")
    git(r, "init", "-q"); git(r, "config", "user.email", "t@t"); git(r, "config", "user.name", "t")
    git(r, "add", "-A"); git(r, "commit", "-q", "-m", "init")
    return r


def test_a_card_edit_runs_the_test_that_compares_the_card_with_its_command():
    """2026-12-23: the kpi card named two options the command's help did not show; its own pull request was green and
    a batch of 27 pull requests went red on tests/test_methods.py."""
    assert "tests/test_methods.py" in testcost.REGISTRY_INTEGRITY[testcost.REGISTRY_TOOLS]


def test_a_tools_yaml_edit_selects_the_changed_entry_tests_and_the_integrity_set_only(tmp_path):
    r = _registry_repo(tmp_path)
    f = r / "fieldkit" / "desk" / "tools.yaml"
    f.write_text(f.read_text().replace("id: gamma", "id: gamma\n  title: new"))   # gamma changed, alpha did not
    got = {Path(t).name for t in testcost.plan(r, paths=["fieldkit/desk/tools.yaml"])["tests"]}
    assert got == {"test_cards.py"}                      # noise and beta are not selected, integrity is
    f.write_text(f.read_text().replace("pytest, tests/test_alpha.py", "pytest, tests/test_alpha.py, x"))
    got = {Path(t).name for t in testcost.plan(r, paths=["fieldkit/desk/tools.yaml"])["tests"]}
    assert got == {"test_cards.py", "test_alpha.py"}      # the changed entry's own test command and module importers


def test_a_removed_tools_entry_or_unparseable_file_keeps_the_wide_mapping(tmp_path):
    r = _registry_repo(tmp_path)
    f = r / "fieldkit" / "desk" / "tools.yaml"
    f.write_text("tools:\n- id: alpha\n  path: ${FIELDKIT}/fieldkit/alpha\n  test: [pytest, tests/test_alpha.py]\n")
    wide = {Path(t).name for t in testcost.plan(r, paths=["fieldkit/desk/tools.yaml"])["tests"]}
    assert "test_noise.py" in wide                       # cannot prove what a removal breaks: every importer runs
    f.write_text("tools:\n- id: alpha\n  title: changed\n  path: ${FIELDKIT}/fieldkit/alpha\n  test: [pytest, tests/test_alpha.py]\n")
    assert "test_noise.py" in {Path(t).name for t in testcost.plan(r, paths=["fieldkit/desk/tools.yaml"])["tests"]}  # removal + a change
    f.write_text("tools: [unclosed\n")
    assert "test_noise.py" in {Path(t).name for t in testcost.plan(r, paths=["fieldkit/desk/tools.yaml"])["tests"]}


def test_a_cli_edit_selects_the_tests_naming_the_changed_command_not_every_importer(tmp_path):
    r = _registry_repo(tmp_path)
    (r / "tests" / "test_beta.py").write_text("import fieldkit.cli\n\ndef test_b():\n    assert 'betacmd'\n")
    narrow = testcost.plan(r, paths=["fieldkit/cli.py"], diff_lines=lambda q: ['+    if args[:1] == ["betacmd"]:'])
    assert {Path(t).name for t in narrow["tests"]} == {"test_beta.py"}
    wide = testcost.plan(r, paths=["fieldkit/cli.py"], diff_lines=lambda q: ["+    x = 2"])   # names nothing: keep wide
    assert {"test_alpha.py", "test_noise.py"} <= {Path(t).name for t in wide["tests"]}

def test_a_merge_in_progress_stages_only_the_branch_side_files(tmp_path):
    """TESTS ONCE: files arriving from the base passed the base's CI; only the branch's own files are tested."""
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=a@b", "-c", "user.name=t", *a],
                       check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    (tmp_path / "base.txt").write_text("0\n")
    git("add", "-A"); git("commit", "-qm", "0")
    git("checkout", "-qb", "feat")
    (tmp_path / "mine.txt").write_text("1\n")
    git("add", "-A"); git("commit", "-qm", "mine")
    git("checkout", "-q", "main")
    (tmp_path / "theirs.txt").write_text("2\n")
    git("add", "-A"); git("commit", "-qm", "theirs")
    git("checkout", "-q", "feat")
    git("merge", "--no-commit", "--no-ff", "main")
    assert testcost.staged_files(tmp_path) == []


def test_a_merge_tests_only_what_the_branch_itself_changed_in_the_cli_hub(tmp_path):
    """Owner 2026-11-09: a merge of main into a branch ran ~420 test files (fieldkit/cli.py fans out) at 73-81 C.
    The registry narrowing must read the branch's own change (merge base -> HEAD), not main's lines that arrive."""
    def g(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=a@b", "-c", "user.name=t", *a],
                       check=True, capture_output=True)
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "tests").mkdir()
    for name in ("__init__", "cli"):
        (tmp_path / "fieldkit" / f"{name}.py").write_text("CMDS = []\nEND = 1\n")
    (tmp_path / "tests" / "test_mine.py").write_text("def test_x():\n    assert 'mine-cmd'\n")
    (tmp_path / "tests" / "test_theirs.py").write_text("def test_x():\n    assert 'their-cmd'\n")
    g("init", "-q", "-b", "main")
    g("add", "-A"); g("commit", "-qm", "0")
    g("checkout", "-qb", "feat")
    (tmp_path / "fieldkit" / "cli.py").write_text("CMDS = ['mine-cmd']\nEND = 1\n")
    g("commit", "-qam", "mine")
    g("checkout", "-q", "main")
    (tmp_path / "fieldkit" / "cli.py").write_text("CMDS = []\nEND = 1\nOTHER = ['their-cmd']\n")
    g("commit", "-qam", "theirs")
    g("checkout", "-q", "feat")
    r = subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=a@b", "-c", "user.name=t", "merge", "--no-commit", "--no-ff", "main"],
                       capture_output=True, text=True)
    mb = testcost.merge_base(tmp_path)
    assert mb, (r.stdout, r.stderr)
    paths = ["fieldkit/cli.py"]
    names = lambda own: {Path(t).name for t in testcost.plan(tmp_path, paths=paths, own_base=own)["tests"]}
    assert names(mb) == {"test_mine.py"}                       # only what the branch itself changed
    assert "test_theirs.py" in names(None)                     # without the merge base main's lines count too


def test_staged_says_what_ci_will_run_and_runs_nothing_without_local(repo, capsys, monkeypatch):
    """Owner order 2026-11-15: tests run on GitHub, not here. `staged` names them; only --local runs them."""
    _hub_repo(repo, 3)
    (repo / "fieldkit" / "a" / "b.py").write_text("X = 4\n")
    git(repo, "add", "-A")
    ran = []
    monkeypatch.setattr(testcost.subprocess, "call", lambda *a, **k: ran.append(a) or 0)
    assert testcost.main(["staged", "--repo", str(repo)]) == 0
    assert "GitHub CI (Linux and Windows) will run" in capsys.readouterr().err and not ran
    assert testcost.main(["staged", "--local", "--repo", str(repo)]) == 0
    assert ran and "pytest" in ran[0][0]


def test_a_plan_row_runs_the_test_of_command_names():
    # main red 2026-12-23: docs/plan/rows/G17.88.md merged with a `fieldkit ...` line naming no command. A row file is a
    # document that no test names, so its pull request ran nothing; tests/test_cmdtree.py then failed for everybody else.
    pl = testcost.plan(ROOT, paths=["docs/plan/rows/G18.1.md"], diff_lines=lambda q: [])
    assert "test_cmdtree.py" in {Path(t).name for t in pl["tests"]}


def test_a_project_with_its_own_test_command_is_told_that_command(repo, capsys, monkeypatch):
    """P41f: a Go change listed no test at all, though the project's record names `go test ./...` for internal/."""
    go = repo.parent / "Gorilla.Opencode"
    (go / "internal").mkdir(parents=True)
    git(go, "init", "-q")
    (go / "internal" / "a.go").write_text("package a\n")
    git(go, "add", "internal/a.go")
    assert testcost.main(["staged", "--repo", str(go)]) == 0
    assert "tests the staged files with: go test ./..." in capsys.readouterr().err
    assert testcost.project_commands(go, ["README.md"]) == []           # the record does not name it: nothing is said
    assert testcost.project_commands(repo, ["internal/a.go"]) == []     # no record claims this folder
    from fieldkit.cookbook import registry
    own = {"tests": [{"cmd": "fieldkit testcost staged", "paths": ["fieldkit/"]}, {"cmd": "cargo test", "paths": ["fieldkit/"]}]}
    monkeypatch.setattr(registry, "by_cwd", lambda _: own)
    assert testcost.project_commands(repo, ["fieldkit/x.py"]) == ["cargo test"], "a record that names this command itself"


def test_the_hook_prints_the_reason_testcost_gave_when_nothing_runs():
    hook = (ROOT / "hooks" / "pre-commit").read_text(encoding="utf-8")
    line = next(x for x in hook.splitlines() if "nothing runs here; CI runs" in x)
    assert "${TC_WHY:-" in line                                           # its own reason first, the guess only without one


def test_the_real_map_sends_a_change_of_the_plan_line_to_the_tests_that_carry_it():
    """G19.180: a longer plan line put test_antigravity_rotate_300k.py over its cap and no pull request had chosen it."""
    also = testcost.testmap_also(ROOT)
    for changed in ("fieldkit/masterplan.py", "fieldkit/plan.py", "fieldkit/master_words.yaml"):
        for t in ("tests/test_antigravity_rotate_300k.py", "tests/test_handover_starts_first_time.py"):
            assert any(testcost._glob_match(changed, g) and t in ts for g, ts in also), (changed, t)
