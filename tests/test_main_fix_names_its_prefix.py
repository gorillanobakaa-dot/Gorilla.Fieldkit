"""G18.33: the refusal of the lesson gate names the branch prefix it matched and says how to get out."""
import subprocess

from fieldkit.method import mainfix


def test_refusal_names_the_prefix_and_the_way_out():
    why = mainfix.is_main_fix("fix/main-fix-gate-reads-a-tag", [])
    assert "fix/main-" in why and "rename" in why


def test_other_branch_names_are_not_matched():
    assert mainfix.is_main_fix("fix/lesson-gate-x", ["plain subject"]) == ""


def test_a_merge_commit_that_names_the_branch_is_not_a_fix(tmp_path):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=you@example.com", "-C", str(tmp_path), *a],
                       check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "start")
    git("switch", "-q", "-c", "fix/x-main-red-gate")
    git("commit", "-q", "--allow-empty", "-m", "one question for all")
    git("switch", "-q", "main")
    git("commit", "-q", "--allow-empty", "-m", "other work")
    git("switch", "-q", "fix/x-main-red-gate")
    git("merge", "-q", "-m", "Merge branch 'main' into fix/x-main-red-gate", "main")
    git("update-ref", "refs/remotes/origin/main", "main")
    assert mainfix.gate(tmp_path) is None
    git("commit", "-q", "--allow-empty", "-m", "so the lint passes: main was red since 01:05")
    assert "main was red" in mainfix.gate(tmp_path)


def test_a_branch_git_cannot_read_is_not_passed(tmp_path):
    import pytest
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True, capture_output=True)
    with pytest.raises(RuntimeError, match="was not checked"):
        mainfix.gate(tmp_path)
