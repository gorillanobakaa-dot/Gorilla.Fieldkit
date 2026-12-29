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
    assert "PROOFS started" in said and "2 changed proof list(s)" in said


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
