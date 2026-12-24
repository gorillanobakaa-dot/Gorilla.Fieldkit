"""G18.107: a job's folder is made before the job, so a start takes seconds."""
import subprocess

import pytest

from fieldkit.core import oslock
from fieldkit.lifecycle import spares, worktrees

make = worktrees.make                                      # conftest replaces it for every other test


@pytest.fixture()
def place(tmp_path):
    """A repository whose origin/main is one commit ahead of the spare made from it."""
    repo, root = tmp_path / "repo", tmp_path / "scratch"
    repo.mkdir(), root.mkdir()

    def git(*a, cwd=repo):
        return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(text):
        (repo / "a.txt").write_text(text, encoding="utf-8")
        git("add", ".")
        git("commit", "-q", "-m", text)
        git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("init", "-q")
    commit("one")
    return repo, root, git, commit


def marks(root):
    return sorted(root.glob(f"{spares.PREFIX}*{spares.READY}"))


def test_a_job_gets_the_folder_made_ahead_at_the_newest_main(place):
    repo, root, git, commit = place
    assert spares.stock(repo, want=1, root=root) == 1 and spares.stock(repo, want=1, root=root) == 0
    commit("two")
    added = []

    def run(cmd, **kw):
        added.append("add" in cmd)
        return worktrees.fkproc.run(cmd, **kw)
    path, _why = make(repo, "T-1", root=root, fetch=False, run=run)
    assert not any(added) and path.name == "wt-job-T-1"
    assert (path / "a.txt").read_text(encoding="utf-8") == "two" and git("status", "--porcelain", cwd=path) == ""
    assert not list(root.glob(f"{spares.PREFIX}*.*[!k]")) and git("rev-parse", "HEAD", cwd=path) == git("rev-parse", "HEAD")
    assert make(repo, "T-2", root=root, fetch=False)[0].is_dir()             # none left: it is made the long way


def test_a_spare_of_another_project_is_left_alone(place):
    repo, root, _git, _commit = place
    spares.stock(repo, want=1, root=root)
    marks(root)[0].write_text("another", encoding="utf-8")
    assert spares.take(repo, root / "wt-job-T-3", "origin/main", root) is False and len(marks(root)) == 1


def test_what_a_cut_off_run_left_is_finished_or_removed(place):
    repo, root, _git, _commit = place
    spares.stock(repo, want=3, root=root)
    cut, claimed, gone = marks(root)
    cut.unlink()                                                             # stopped before it was ready
    (cut.with_suffix("") / "a.txt").unlink()
    claimed.rename(claimed.with_suffix(".999999999"))                        # its start died
    worktrees.fkproc.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(gone.with_suffix(""))])
    assert spares.stock(repo, want=2, root=root) == 1
    assert marks(root) == [cut, claimed] and (cut.with_suffix("") / "a.txt").is_file()


def test_git_failing_once_costs_no_spare_and_failing_always_ends_with_its_words(place, capsys):
    """2026-12-24, 01:09: one git call failed on a busy Windows runner, nothing said why, and 17 merges waited for it."""
    repo, root, _git, _commit = place
    seen = []

    def flaky(bad):
        def run(cmd, **kw):
            if "add" in cmd:
                seen.append(cmd)
                if len(seen) <= bad:
                    return subprocess.CompletedProcess(cmd, 128, "", "fatal: Permission denied")
            return worktrees.fkproc.run(cmd, **kw)
        return run
    assert spares.stock(repo, want=1, root=root, run=flaky(1)) == 1 and len(marks(root)) == 1 and len(seen) == 2
    seen.clear()
    assert spares.stock(repo, want=2, root=root, run=flaky(99)) == 0 and len(seen) == spares.TRIES, "it ends, never a loop"
    assert "git worktree ended 128: fatal: Permission denied" in capsys.readouterr().err


def test_one_program_makes_spares_at_a_time(place):
    repo, root, _git, _commit = place
    with oslock.held(root / f"{spares.PREFIX}stock.lock", 1):
        assert spares.stock(repo, want=1, root=root) == 0
    assert not marks(root)


def test_a_small_or_hot_laptop_keeps_one(monkeypatch):
    from fieldkit.lifecycle import routing
    for places, spare in ((1, 1), (3, 1), (8, 4)):
        monkeypatch.setattr(routing, "places", lambda d, mode, n=places: (n, ""))
        assert spares.wanted() == spare
