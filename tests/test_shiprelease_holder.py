"""`ship audit` when another worktree holds the base: it must not suggest `git switch main`, which git refuses."""
import subprocess
import sys

from fieldkit.method import shiprelease


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                   check=True, capture_output=True)


def test_base_held_by_another_worktree(tmp_path):
    repo, side = tmp_path / "repo", tmp_path / "side"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "one")
    _git(repo, "worktree", "add", "-q", "-b", "work", str(side))
    row = shiprelease.audit(side, offline=True)["rows"][0]
    assert row["check"] == "checkout" and "already checked out in worktree" in row["say"]
    assert "git switch main" not in row["run"]
    assert ("; " if sys.platform == "win32" else " && ") in row["run"]
