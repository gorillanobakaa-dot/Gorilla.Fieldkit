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


def test_a_job_for_an_open_pull_request_stands_on_its_branch_from_the_start(place):
    """G19.155: two jobs stood in a folder on no branch, committed there, and what they sent was refused."""
    repo, root, git, commit = place
    first = git("rev-parse", "HEAD")
    commit("two")
    git("update-ref", "refs/remotes/origin/fix/x", first)
    head = lambda p: git("rev-parse", "--abbrev-ref", "HEAD", cwd=p)  # noqa: E731
    path, why = make(repo, "T-1", root=root, fetch=False, branch="fix/x")
    assert head(path) == "fix/x" and git("rev-parse", "HEAD", cwd=path) == first and "branch fix/x" in why
    held, why = make(repo, "T-2", root=root, fetch=False, branch="fix/x")          # git gives a branch to one folder
    assert head(held) == "HEAD" and "wt-job-T-1 holds the branch fix/x" in why and head(path) == "fix/x"
    gone, why = make(repo, "T-3", root=root, fetch=False, branch="fix/none")
    assert head(gone) == "HEAD" and "no branch fix/none" in why
    git("update-ref", "refs/remotes/origin/fix/y", first)
    git("branch", "fix/y", "HEAD")                                                # a commit GitHub does not have
    kept, why = make(repo, "T-4", root=root, fetch=False, branch="fix/y")
    assert git("rev-parse", "HEAD", cwd=kept) == git("rev-parse", "HEAD") != first and "GitHub does not have" in why


def test_the_branch_is_read_from_the_briefs_the_harness_writes():
    from fieldkit.lifecycle import keeper, slotfill
    pr = {"number": 7, "headRefName": "fix/x", "headRefOid": "a" * 40}
    assert worktrees.pr_branch(keeper.conflict_brief(pr, "G1.1")) == "fix/x"
    assert worktrees.pr_branch(keeper.fix_brief(pr, "G1.1", [], [])) == "fix/x"
    led = {"T-1": {"status": "failed", "plan": "G1.1", "pr": "https://github.com/o/r/pull/7", "branch": "fix/x", "brief": "", "at": "1"}}
    for state, branch in (("OPEN", "fix/x"), ("MERGED", "")):
        p = type("P", (), {"pr_merged": lambda self, n, s=state: {"state": s}})()
        text, _open = slotfill.continue_text(p, led, ["G1.1"])
        assert "pull/7" in text and worktrees.pr_branch(text) == branch
    asked = lambda repo, name, branch="": branch  # noqa: E731
    assert worktrees.maker(keeper.conflict_brief(pr, "G1.1"), asked)("r", "T-1") == "fix/x"
    assert worktrees.maker("# another job", asked) is asked
    assert worktrees.pr_branch("# Repair PR 7 (fix/x): a\n# Repair PR 8 (fix/y): b\n") == ""       # two: the job chooses


def test_a_borrowed_folder_goes_back_clean_and_the_next_job_gets_it(place):
    """G19.132 2026-12-30: the keeper's plan change wrote 6,619 files and deleted them all, ten times in two hours."""
    repo, root, git, commit = place
    spares.stock(repo, want=1, root=root)
    commit("two")
    shelf, wt = spares.Shelf(repo, root=root), root / "wt"
    assert shelf.take(wt) and (wt / "a.txt").read_text(encoding="utf-8") == "two" and not marks(root)
    git("switch", "-q", "-c", "plan/x", cwd=wt)
    (wt / "a.txt").write_text("half", encoding="utf-8")
    (wt / "left.txt").write_text("x", encoding="utf-8")
    (wt / "__pycache__").mkdir()
    (wt / "__pycache__" / "m.pyc").write_bytes(b"1")
    assert spares.give_back(repo, wt, root, want=1) and not wt.exists()
    (mark,) = marks(root)
    back = mark.with_suffix("")
    assert (back / "a.txt").read_text(encoding="utf-8") == "two" and not (back / "left.txt").exists()
    assert (back / "__pycache__" / "m.pyc").is_file() and len(list(root.glob(f"{back.name}.*"))) == 1
    git("branch", "-D", "plan/x")                                             # the folder no longer holds the branch
    assert shelf.take(root / "wt2") and not marks(root)


def test_a_full_shelf_or_a_folder_git_will_not_move_is_left_to_the_caller(place):
    repo, root, git, _commit = place
    spares.stock(repo, want=1, root=root)
    git("worktree", "add", "-q", "--detach", str(root / "wt"))
    assert not spares.give_back(repo, root / "wt", root, want=1) and (root / "wt" / "a.txt").is_file()

    def held(cmd, **kw):
        if "move" in cmd:
            return subprocess.CompletedProcess(cmd, 1, "", "Permission denied")
        return worktrees.fkproc.run(cmd, **kw)
    assert not spares.give_back(repo, root / "wt", root, run=held, want=2)
    assert (root / "wt" / "a.txt").is_file()
    assert [p for p in root.glob(f"{spares.PREFIX}*.*") if p.suffix != ".lock"] == marks(root)      # no claim is left


def test_a_shelf_that_cannot_help_says_no_and_raises_nothing(place, tmp_path, monkeypatch, capsys):
    repo, root, _git, _commit = place
    assert not spares.Shelf(repo, root=root).take(root / "wt") and not spares.Shelf(repo, root=root).back(root / "wt")
    assert not spares.Shelf(tmp_path, root=root).take(root / "wt")            # not in git

    def refused(*a, **k):
        raise worktrees.Refused("did not move to origin/main")
    monkeypatch.setattr(spares, "take", refused)
    assert not spares.Shelf(repo, root=root).take(root / "wt") and "did not move" in capsys.readouterr().err
