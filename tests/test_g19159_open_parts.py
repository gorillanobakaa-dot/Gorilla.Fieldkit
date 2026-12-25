"""G19.159 parts 2, 3, 5, 6 (2026-12-25): a mistake a check of seconds can see is named before a CI run."""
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


def test_a_note_passes_the_gate_and_is_printed():
    rep = {"ok": True, "ran": [{"id": "new-tests", "what": "w", "ok": True, "secs": 0, "said": "NOTE: not checked: a", "fix": "f"}],
           "failed": [], "skipped": [], "files": 1}
    assert any("NOTE: not checked: a" in x for x in shippreflight.lines(rep))


def test_the_audit_lists_a_file_only_test_with_no_gate(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "fieldkit" / "method").mkdir(parents=True)
    (tmp_path / "fieldkit" / "method" / "preflight.yaml").write_text("gates: []  # test_named.py\n", encoding="utf-8")
    body = "from pathlib import Path\ndef test_a():\n    assert Path(__file__).read_text()\n"
    for n in ("test_bare.py", "test_named.py"):
        (tmp_path / "tests" / n).write_text(body, encoding="utf-8")
    (tmp_path / "tests" / "test_busy.py").write_text(body + "def test_b(tmp_path): pass\n", encoding="utf-8")
    assert preflightaudit.file_only_tests(tmp_path) == ["test_bare.py"]


def test_the_keepers_red_fix_brief_starts_with_the_repair_round():
    pr = {"number": 1, "headRefName": "fix/x", "headRefOid": "a" * 40}
    brief = keeper.fix_brief(pr, "G1", ["tests/t.py::test_a"], ["E boom"])
    assert brief.index("First step (cookbook procedure repair-round)") < brief.index("Do: `git fetch")
