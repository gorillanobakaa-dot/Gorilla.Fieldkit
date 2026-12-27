"""G19.132: `git worktree list` is asked once per state of the folders, and again after any change to them."""
import subprocess

from fieldkit.lifecycle import worktrees


def _git(cwd, *a):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.email=a@b", "-c", "user.name=n", *a], check=True,
                   capture_output=True)


def _repo(tmp_path):
    main = tmp_path / "main"
    main.mkdir()
    subprocess.run(["git", "init", "-q", str(main)], check=True, capture_output=True)
    (main / "f").write_text("x", encoding="utf-8")
    _git(main, "add", "f")
    _git(main, "commit", "-q", "-m", "one")
    return main


def _counted(monkeypatch):
    real, calls = worktrees._git, []
    monkeypatch.setattr(worktrees, "_git", lambda *a, **k: calls.append(a) or real(*a, **k))
    worktrees._LISTS.clear()
    return calls


def test_the_same_answer_is_not_asked_twice_and_a_change_asks_again(tmp_path, monkeypatch):
    main = _repo(tmp_path)
    calls = _counted(monkeypatch)
    first = worktrees.worktree_list(main)
    assert worktrees.worktree_list(main) == first and worktrees.listed(main) and len(calls) == 1   # eighteen reads, one start
    _git(main, "worktree", "add", "-q", "-b", "job", str(tmp_path / "wt-job"))                      # a folder is added
    after = worktrees.worktree_list(main)
    assert len(calls) == 2 and "wt-job" in after[1] and "wt-job" not in first[1]
    _git(tmp_path / "wt-job", "checkout", "-q", "-b", "other")                                      # a branch taken in a folder
    assert "refs/heads/other" in worktrees.worktree_list(main)[1] and len(calls) == 3
    _git(main, "worktree", "remove", "--force", str(tmp_path / "wt-job"))                           # a folder is removed
    assert "wt-job" not in worktrees.worktree_list(main)[1] and len(calls) == 4


def test_a_runner_handed_in_always_asks_and_a_failure_is_not_kept(tmp_path, monkeypatch):
    main = _repo(tmp_path)
    calls = _counted(monkeypatch)
    worktrees.worktree_list(main, run=subprocess.run)
    worktrees.worktree_list(main, run=subprocess.run)
    assert len(calls) == 2
    rc, _ = worktrees.worktree_list(tmp_path / "nowhere")
    assert rc != 0 and not worktrees._LISTS


def test_a_failed_answer_of_a_readable_repository_is_asked_again(tmp_path, monkeypatch):
    main = _repo(tmp_path)                                    # the folders are readable, so a signature exists
    assert worktrees._list_sign(main) is not None
    answers = [(1, "fatal: boom"), (0, "worktree x\n")]
    calls = []
    monkeypatch.setattr(worktrees, "_git", lambda *a, **k: calls.append(a) or answers[len(calls) - 1])
    worktrees._LISTS.clear()
    assert worktrees.worktree_list(main)[0] == 1 and not worktrees._LISTS
    assert worktrees.worktree_list(main) == (0, "worktree x\n") and len(calls) == 2
