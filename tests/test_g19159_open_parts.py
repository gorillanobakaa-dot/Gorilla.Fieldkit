"""G19.159 parts 2, 3, 5, 6 (2026-12-25): a mistake a check of seconds can see is named before a CI run."""
import subprocess
import types

from fieldkit.hog import registry
from fieldkit.lifecycle import keeper
from fieldkit.method import leakguard, newtests, preflightaudit, shippreflight


def test_a_test_that_leaves_the_hog_registry_changed_is_named(monkeypatch):
    before = leakguard.snapshot()
    assert before["tables"] and any(k == "fieldkit.hog.registry._PARTS" for k in before["tables"])   # the case is there
    assert leakguard.leaks(before, grace_s=0) == []
    registry._PARTS["leak-probe"] = 1
    try:
        found = " | ".join(leakguard.leaks(before, grace_s=0))
    finally:
        registry._PARTS.pop("leak-probe", None)
    assert "fieldkit.hog.registry._PARTS" in found


def test_a_table_rebound_without_monkeypatch_is_named():
    before = leakguard.snapshot()
    was = registry._PART_KIDS
    registry._PART_KIDS = {}
    try:
        found = " | ".join(leakguard.leaks(before, grace_s=0))
    finally:
        registry._PART_KIDS = was
    assert "fieldkit.hog.registry._PART_KIDS" in found


_INNER = """
import pytest
from fieldkit.hog import registry

def test_leaks_a_part():
    registry._PARTS["x"] = 1

def test_rebinds_a_table():
    registry._PART_KIDS = {}

@pytest.mark.usefixtures("loop_parts_empty")
def test_marks_with_the_fixture():
    registry.mark("y")
    registry._PARTS["x"] = 1
"""


def test_the_real_teardown_fails_a_test_that_leaves_a_table_changed(tmp_path):
    """The road a leaking test takes in CI: the real tests/conftest.py hooks, one inner pytest. It goes red when a blanket
    restore of the tables comes back before the leak guard looks."""
    import os
    import sys
    from pathlib import Path
    from fieldkit import proc
    here = Path(__file__).parent
    (tmp_path / "test_inner.py").write_text(_INNER, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(here), str(here.parent)])}
    r = proc.run([sys.executable, "-m", "pytest", "-p", "conftest", "-p", "no:cacheprovider", "-rA", "-q",
                  "--rootdir", str(tmp_path), str(tmp_path / "test_inner.py")],
                 cwd=str(tmp_path), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                 timeout=120, stdin=subprocess.DEVNULL)
    out = r.stdout + r.stderr
    assert "FAILED test_inner.py::test_leaks_a_part" in out, out[-2000:]
    assert "FAILED test_inner.py::test_rebinds_a_table" in out, out[-2000:]
    assert "PASSED test_inner.py::test_marks_with_the_fixture" in out, out[-2000:]
    assert "LEAK:" in out and "fieldkit.hog.registry._PARTS changed" in out and "fieldkit.hog.registry._PART_KIDS changed" in out


def test_the_new_tests_gate_names_each_skipped_test_and_passes():
    out = "tests/test_a.py::test_x SKIPPED (needs xdist)\ntests/test_a.py::test_y PASSED\n"
    assert newtests.skipped(out) == ["tests/test_a.py::test_x (needs xdist)"]
    diff = "+++ b/tests/test_a.py\n@@ -0,0 +1,2 @@\n"
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as d:
        (pathlib.Path(d) / "tests").mkdir()
        (pathlib.Path(d) / "tests" / "test_a.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
        run = lambda argv, **kw: types.SimpleNamespace(returncode=0, stderr="", stdout=diff if argv[0] == "git" else out)
        said = newtests.gate(d, run=run)
    assert said.startswith(shippreflight.NOTE) and "test_x (needs xdist)" in said


def _noted(root):
    return "NOTE: not checked: a"


def _found(root):
    return "a real finding"


def test_a_gate_that_answers_with_a_note_passes_and_a_finding_does_not(tmp_path):
    assert shippreflight._run_fn({"id": "n", "fn": "test_g19159_open_parts:_noted"}, tmp_path)[:2] == (True, "NOTE: not checked: a")
    assert shippreflight._run_fn({"id": "f", "fn": "test_g19159_open_parts:_found"}, tmp_path)[0] is False


def test_a_note_passes_the_gate_and_is_printed():
    rep = {"ok": True, "ran": [{"id": "new-tests", "what": "w", "ok": True, "secs": 0, "said": "NOTE: not checked: a", "fix": "f"}],
           "failed": [], "skipped": [], "files": 1}
    assert any("NOTE: not checked: a" in x for x in shippreflight.lines(rep))


def _repo(tmp_path, reasons=""):
    (tmp_path / "tests" / "sub").mkdir(parents=True)
    (tmp_path / "fieldkit" / "method").mkdir(parents=True)
    (tmp_path / "fieldkit" / "method" / "preflight.yaml").write_text("gates: []  # test_named.py\n" + reasons, encoding="utf-8")
    body = "from pathlib import Path\ndef test_a():\n    assert Path(__file__).read_text()\n"
    for n in ("test_bare.py", "test_named.py", "sub/test_deep.py"):
        (tmp_path / "tests" / n).write_text(body, encoding="utf-8")
    (tmp_path / "tests" / "test_busy.py").write_text(body + "def test_b(tmp_path): pass\n", encoding="utf-8")
    return tmp_path


def test_the_audit_lists_a_file_only_test_with_no_gate_or_reason_also_in_a_subfolder(tmp_path):
    assert preflightaudit.file_only_tests(_repo(tmp_path)) == ["sub/test_deep.py", "test_bare.py"]


def test_a_written_reason_clears_one_file_only_test_and_an_empty_one_does_not(tmp_path):
    root = _repo(tmp_path, 'file_only_reasons:\n  test_bare.py: "reads one file of the owner"\n  sub/test_deep.py: "  "\n')
    assert preflightaudit.file_only_tests(root) == ["sub/test_deep.py"]


def test_the_audit_exits_3_on_a_file_only_test_with_neither(tmp_path, capsys):
    root = _repo(tmp_path)
    assert preflightaudit.main(["--repo", str(root)]) == 3
    out = capsys.readouterr().out
    assert "GAP" in out and "tests/test_bare.py" in out and "tests/sub/test_deep.py" in out


def test_the_keepers_red_fix_brief_starts_with_the_repair_round():
    pr = {"number": 1, "headRefName": "fix/x", "headRefOid": "a" * 40}
    brief = keeper.fix_brief(pr, "G1", ["tests/t.py::test_a"], ["E boom"])
    assert brief.index("First step (cookbook procedure repair-round)") < brief.index("Do: `git fetch")
