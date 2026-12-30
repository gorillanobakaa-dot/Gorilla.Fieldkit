"""G19.532: a changed proof list is run at GitHub on the pushed branch, before the merge."""
from types import SimpleNamespace

from fieldkit.method import proofpush


def _git(names):
    return lambda cmd, **kw: SimpleNamespace(returncode=0, stdout="\n".join(names) + "\n")


def _gh(calls, ok=True, err=""):
    def gh(*args):
        calls.append(args)
        return ok, "", err
    return gh


def test_a_push_that_changed_a_proof_list_starts_its_run():
    calls = []
    names = ["tests/a_mutations.yaml", "fieldkit/x.py", "fieldkit/desk/b.mutations.yaml", ".github/c_mutations.yaml",
             "tests/test_mutations.py", "tests/d_mutations.yml"]
    said = proofpush.after_push(".", "fix/x", "main", _gh(calls), True, run=_git(names))
    assert calls == [("workflow", "run", "proofs.yml", "--ref", "fix/x", "-f",
                      "only=fieldkit/desk/b.mutations.yaml,tests/a_mutations.yaml")]
    assert "PROOFS started" in said and "2 proof list(s)" in said


def test_a_push_without_a_proof_list_starts_nothing():
    calls = []
    assert proofpush.after_push(".", "fix/x", "main", _gh(calls), True, run=_git(["fieldkit/x.py"])) == ""
    assert calls == []


def test_a_push_that_is_not_real_starts_nothing():
    calls = []
    assert proofpush.after_push(".", "fix/x", "main", _gh(calls), False, run=_git(["tests/a_mutations.yaml"])) == ""
    assert calls == []


def test_a_refused_start_says_the_command_and_never_fails_the_push():
    said = proofpush.after_push(".", "fix/x", "main", _gh([], ok=False, err="HTTP 403"), True,
                                run=_git(["tests/a_mutations.yaml"]))
    assert "PROOFS NOT started (HTTP 403)" in said
    assert "gh workflow run proofs.yml --ref fix/x -f only=tests/a_mutations.yaml" in said

    def boom(*a, **kw):
        raise OSError("no git")
    assert "PROOFS NOT started: OSError" in proofpush.after_push(".", "fix/x", "main", _gh([]), True, run=boom)


SRC = "def a():\n    return 1\n\n\ndef b():\n    return 2\n"
ROW = "- file: m.py\n  swap: ['    return {n}', '    return 9']\n"


def _repo(tmp_path, diff):
    """Two functions and one proof list for each; git answers by its verb."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "m.py").write_text(SRC, encoding="utf-8")
    for n, name in ((1, "a"), (2, "b")):
        (tmp_path / "tests" / f"{name}_mutations.yaml").write_text(ROW.format(n=n), encoding="utf-8")

    def git(cmd, **kw):
        out = diff if "-U0" in cmd else "m.py\n" if "--name-only" in cmd else "tests/a_mutations.yaml\ntests/b_mutations.yaml\n"
        return SimpleNamespace(returncode=0, stdout=out)
    return git


def test_g19_482_an_edited_function_runs_the_lists_that_swap_in_it(tmp_path):
    """2026-12-28: slotfill.own_request was edited, its old list never ran, and main's proofs run turned red."""
    calls = []
    git = _repo(tmp_path, "--- a/m.py\n+++ b/m.py\n@@ -6 +6 @@ def b():\n-    return 3\n+    return 2\n")
    said = proofpush.after_push(tmp_path, "fix/x", "main", _gh(calls), True, run=git)
    assert calls[0][-1] == "only=tests/b_mutations.yaml", "the list of a(), which nobody edited, does not run"
    assert "1 proof list(s)" in said


def test_g19_482_a_line_between_functions_and_a_deleted_file_run_nothing(tmp_path):
    calls = []
    git = _repo(tmp_path, "+++ b/m.py\n@@ -3 +3 @@\n-x\n+\n+++ b/gone.py\n@@ -1 +1 @@\n-x\n+y\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n")
    assert proofpush.after_push(tmp_path, "fix/x", "main", _gh(calls), True, run=git) == "" and calls == []


def test_g19_482_a_line_taken_out_of_a_function_counts_as_an_edit():
    assert proofpush.edited_lines("+++ b/m.py\n@@ -7,2 +6,0 @@\n-x\n-y\n") == {"m.py": [(6, 6)]}
