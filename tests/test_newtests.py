"""G19.159 part 4 (owner, 2026-12-25): the tests a change adds or edits run once before the push, and nothing more.
The rule TESTS ONCE stands; these tests fail when the exception grows past its limits."""
import subprocess
import sys
import types

from fieldkit.method import newtests

DIFF = """diff --git a/tests/test_a.py b/tests/test_a.py
--- a/tests/test_a.py
+++ b/tests/test_a.py
@@ -4 +4,2 @@ def test_one():
+    assert 2 == 1
+    pass
@@ -20,0 +22 @@ def helper():
+    return 3
diff --git a/fieldkit/x.py b/fieldkit/x.py
--- a/fieldkit/x.py
+++ b/fieldkit/x.py
@@ -1 +1 @@
+x = 1
"""

SOURCE = """import pytest

def test_one():
    assert 2 == 1
    pass

@pytest.mark.parametrize("n", [1, 2])
def test_two(n):
    assert n


class TestBox:
    def test_inside(self):
        assert True

    def helper(self):
        return 1


def helper():
    x = 1
    return 3
"""


def said(code=0, out=""):
    return types.SimpleNamespace(returncode=code, stdout=out, stderr="")


def test_only_test_files_and_only_added_lines_count():
    assert newtests.changed_lines(DIFF) == {"tests/test_a.py": {4, 5, 22}}


def test_only_the_test_whose_own_lines_changed_is_named():
    assert newtests.tests_at(SOURCE, {4}) == ["test_one"]
    assert newtests.tests_at(SOURCE, {7}) == ["test_two"]            # its decorator is its own line
    assert newtests.tests_at(SOURCE, {14}) == ["TestBox::test_inside"]
    assert newtests.tests_at(SOURCE, {17, 22}) == []                 # a helper is no test: nothing runs
    assert newtests.tests_at("def broken(:", {1}) == []


def fake_repo(tmp_path, tests=1):
    body = "".join(f"def test_n{i}():\n    assert True\n" for i in range(tests))
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text(body, encoding="utf-8")
    return f"+++ b/tests/test_a.py\n@@ -0,0 +1,{2 * tests} @@\n"


def test_a_failed_new_test_refuses_the_push_and_names_itself(tmp_path):
    """2026-12-25: `assert 2 == 1` reached CI three times, half an hour each."""
    diff, calls = fake_repo(tmp_path), []
    def run(argv, **kw):
        calls.append((argv, kw))
        return said(0, diff) if argv[0] == "git" else said(1, "E   assert 2 == 1\nFAILED tests/test_a.py::test_n0\n")
    finding = newtests.gate(tmp_path, run=run)
    assert "FAILED tests/test_a.py::test_n0; E   assert 2 == 1" in finding      # the test and why, both
    argv, kw = calls[-1]
    assert argv[-1] == "tests/test_a.py::test_n0" and kw["timeout"] == newtests.LIMIT_S == 60
    assert newtests.gate(tmp_path, run=lambda argv, **kw: said(0, diff)) is None


def test_the_exception_never_grows_into_the_suite(tmp_path):
    """Owner, 2026-12-25: allowed "as long as it doesn't scope creep". Never a file alone, never more than MOST tests,
    one process; slow, not collected or no test changed: nothing is refused and nothing more runs."""
    diff, runs = fake_repo(tmp_path, tests=40), []
    def run(argv, **kw):
        if argv[0] == "git":
            return said(0, diff)
        runs.append(argv)
        return said(0)
    assert newtests.gate(tmp_path, run=run) is None
    ids = [a for a in runs[0] if a.startswith("tests/")]
    assert len(runs) == 1 and len(ids) == newtests.MOST == 12 and all("::test_" in i for i in ids)
    assert "-n" not in runs[0] and "tests" not in runs[0] and "tests/" not in runs[0]

    def slow(argv, **kw):
        if argv[0] == "git":
            return said(0, diff)
        raise subprocess.TimeoutExpired(argv, 60)
    assert newtests.gate(tmp_path, run=slow) is None                 # slow is not wrong: CI decides
    for code in (2, 3, 4, 5):                                        # interrupted, broken, bad usage, none collected
        assert newtests.gate(tmp_path, run=lambda argv, c=code, **kw: said(0, diff) if argv[0] == "git" else said(c)) is None

    started = []
    def no_test_changed(argv, **kw):
        started.append(argv[0])
        return said(0, "+++ b/fieldkit/x.py\n@@ -1 +1 @@\n")
    assert newtests.gate(tmp_path, run=no_test_changed) is None and started == ["git"]


def test_a_real_failing_test_is_caught_in_a_real_repository(tmp_path):
    """End to end, with git and pytest as they are: the gate runs the one edited test and quotes it."""
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)
    (tmp_path / "tests").mkdir()
    test = tmp_path / "tests" / "test_sum.py"
    test.write_text("def test_kept():\n    raise SystemExit('never run: this test was not edited')\n", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "--no-verify", "-m", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    test.write_text(test.read_text(encoding="utf-8") + "\n\ndef test_sum():\n    assert 2 == 1\n", encoding="utf-8")
    git("commit", "-q", "--no-verify", "-am", "a wrong sum")
    assert newtests.chosen(tmp_path) == ["tests/test_sum.py::test_sum"]
    finding = newtests.gate(tmp_path)
    assert finding and "test_sum" in finding and "test_kept" not in finding, finding
    # another length: a same-size edit in the same second would be read from the old compiled test (seen once here)
    test.write_text(test.read_text(encoding="utf-8").replace("2 == 1", "1 + 1 == 2"), encoding="utf-8")
    git("commit", "-q", "--no-verify", "-am", "the right sum")
    assert newtests.gate(tmp_path) is None


def test_the_gate_is_in_the_push_list_with_its_limit():
    from fieldkit.method import shippreflight
    gate = next(g for g in shippreflight.load() if g["id"] == "new-tests")
    assert gate["fn"] == "fieldkit.method.newtests:gate" and gate["timeout"] >= newtests.LIMIT_S
    assert sys.modules["fieldkit.method.newtests"].MOST <= 12


def test_the_merge_queue_leaves_out_a_gate_that_is_only_for_a_push():
    """2026-12-25 22:51: the queue ran new-tests in the keeper's hidden window and dropped two changes green in CI."""
    from fieldkit.method import shippreflight
    ran = []
    gates = [{"id": "a", "what": "", "fix": "f", "call": lambda repo, run: ran.append("a")},
             {"id": "p", "what": "", "fix": "f", "at": "push", "call": lambda repo, run: ran.append("p") or "refused"}]
    got = shippreflight.preflight(".", gates=gates, files=["x"], at="batch")
    assert got["ok"] and ran == ["a"] and got["skipped"] == ["p"]
    got = shippreflight.preflight(".", gates=gates, files=["x"])
    assert not got["ok"] and [f["id"] for f in got["failed"]] == ["p"]


def test_the_shipped_new_tests_gate_is_only_for_a_push_and_the_queue_asks_as_the_batch(monkeypatch):
    from fieldkit.method import batch, shippreflight
    row = next(g for g in shippreflight.load() if g["id"] == "new-tests")
    assert row["at"] == "push"
    asked = {}
    monkeypatch.setattr(shippreflight, "preflight", lambda work, base, **kw: asked.update(kw) or {"ok": True})
    assert batch._gate("w", "main") == (True, "") and asked == {"at": "batch"}


def test_a_test_marked_needs_console_is_skipped_where_there_is_none():
    import conftest
    from unittest import mock
    item = mock.Mock(name="item")
    item.name = "test_x[console]"
    item.get_closest_marker.return_value = object()
    with mock.patch.object(conftest, "_has_console", return_value=False):
        conftest._skip_without_console([item])
    assert item.add_marker.call_count == 1
    item.add_marker.reset_mock()
    with mock.patch.object(conftest, "_has_console", return_value=True):
        conftest._skip_without_console([item])
    assert item.add_marker.call_count == 0


def test_a_skipped_new_test_is_named_in_a_note_by_a_real_run(tmp_path):
    """pytest -v prints `id SKIPPED (reason)`; with -q the line is a bare dot and nothing could be named."""
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)
    (tmp_path / "tests").mkdir()
    test = tmp_path / "tests" / "test_skip.py"
    test.write_text("def test_kept():\n    pass\n", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "--no-verify", "-m", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    test.write_text(test.read_text(encoding="utf-8")
                    + "\n\nimport pytest\n\n\n" + "@" + "pytest.mark.skip(reason='no xdist here')\ndef test_gone():\n    pass\n", encoding="utf-8")
    git("commit", "-q", "--no-verify", "-am", "a skipped test")
    assert newtests.chosen(tmp_path) == ["tests/test_skip.py::test_gone"]
    note = newtests.gate(tmp_path)
    assert note and note.startswith("NOTE") and "test_skip.py::test_gone" in note and "no xdist here" in note, note
