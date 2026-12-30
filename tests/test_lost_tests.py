"""A test that vanishes in a merge of main is named before the push, also when the branch adds another one."""
import subprocess

import pytest

from fieldkit.method import losttests

A, B, C = ("def test_a():\n    assert 1\n", "def test_b():\n    assert 2\n", "def test_c():\n    assert 3\n")


def git(root, *args, ok=(0,)):
    r = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false",
                        "-c", "commit.gpgsign=false", *args], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode in ok, r.stdout + r.stderr
    return r.stdout.strip()


def put(root, text, message, name="tests/test_x.py"):
    (root / name).parent.mkdir(exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path):
    """main gains test_b in the file the branch works on; the branch adds test_c in a file of its own."""
    git(tmp_path, "init", "-q", "-b", "main")
    put(tmp_path, A, "base")
    git(tmp_path, "checkout", "-q", "-b", "work")
    put(tmp_path, C, "mine", "tests/test_y.py")
    git(tmp_path, "checkout", "-q", "main")
    put(tmp_path, A + B, "theirs")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "main")
    git(tmp_path, "checkout", "-q", "work")
    return tmp_path


def merge(root, text):
    git(root, "merge", "-q", "--no-commit", "--no-ff", "main", ok=(0, 1))      # 1: a conflict, settled by `text`
    put(root, text, "join main")


def test_a_test_main_added_and_the_merge_dropped_is_named(repo):
    merge(repo, A)
    found = losttests.gate(repo)
    assert "test_b" in found and "1 test(s)" in found


def test_a_clean_merge_and_a_moved_test_pass(repo):
    merge(repo, A + B)
    assert losttests.gate(repo) is None
    git(repo, "reset", "-q", "--hard", "HEAD^1")
    git(repo, "merge", "-q", "--no-commit", "--no-ff", "main")
    (repo / "tests" / "test_x.py").write_text(A, encoding="utf-8")
    put(repo, C + B, "join main and move test_b", "tests/test_y.py")
    assert losttests.gate(repo) is None, "moved in the merge itself"
    git(repo, "reset", "-q", "--hard", "HEAD^1")
    merge(repo, A + B)
    put(repo, A, "out")
    put(repo, C + B, "moved", "tests/test_y.py")
    assert losttests.gate(repo) is None


def test_a_test_the_branch_itself_lost_in_the_merge_is_named(repo):
    git(repo, "merge", "-q", "--no-commit", "--no-ff", "main")
    put(repo, "", "join main", "tests/test_y.py")
    assert "test_c" in losttests.gate(repo)


def test_a_test_one_side_took_out_in_its_own_commit_passes(repo):
    put(repo, "X = 1\n", "test_a is obsolete")
    merge(repo, "X = 1\n" + B)
    assert losttests.gate(repo) is None


def test_a_test_put_back_later_or_a_stated_reason_passes(repo):
    merge(repo, A)
    put(repo, A + B, "back")
    assert losttests.gate(repo) is None
    put(repo, A, "again out\n\nWeakens-tests: test_b judged a removed part")
    assert losttests.gate(repo) is None
    git(repo, "reset", "-q", "--hard", "HEAD~2")
    assert "test_b" in losttests.gate(repo)
    git(repo, "commit", "-q", "--allow-empty", "-m", "why\n\nWeakens-tests: test_b judged a removed part")
    assert losttests.gate(repo) is None


ROW = '- file: prog.py\n  swap: ["limit = 5", "limit = 6"]\n  why: "%s"\n'
OTHER = '- file: prog.py\n  swap: ["name = 1", "name = 2"]\n  why: other\n'


@pytest.fixture
def proofs(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "prog.py").write_text("limit = 5\nname = 1\n", encoding="utf-8")
    put(tmp_path, ROW % "the limit" + OTHER, "base", "tests/a_mutations.yaml")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "main")
    git(tmp_path, "checkout", "-q", "-b", "work")
    return tmp_path


def test_a_proof_row_taken_out_while_its_text_stands_is_named(proofs):
    # 2026-12-30: a repair job dropped three rows about other causes; every gate and every test was green
    put(proofs, OTHER, "smaller", "tests/a_mutations.yaml")
    found = losttests.gate(proofs)
    assert "1 proof row(s)" in found and "prog.py: 'limit = 5'" in found
    git(proofs, "commit", "-q", "--allow-empty", "-m", "said\n\nWeakens-tests: the limit is proven elsewhere")
    assert losttests.gate(proofs) is None


def test_a_row_that_moved_was_reworded_or_lost_its_text_is_not_named(proofs):
    put(proofs, OTHER, "out", "tests/a_mutations.yaml")
    put(proofs, ROW % "in other words", "moved", "tests/b_mutations.yaml")
    assert losttests.gate(proofs) is None
    (proofs / "tests" / "b_mutations.yaml").unlink()
    put(proofs, "name = 1\n", "the limit is gone from the code", "prog.py")
    assert losttests.gate(proofs) is None
