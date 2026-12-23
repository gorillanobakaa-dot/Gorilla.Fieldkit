"""G17.113: the keeper's "Plan: ROWS DONE" pull request. A folder of its own per run, gone when the run ends, and a
refusal said in the refuser's words. From 2026-12-15 to 2026-12-23 a folder the first run left refused 44 later runs."""
import shutil
import types
from pathlib import Path

from fieldkit.lifecycle import keeper

STAMP = "20261223-143000"
FILES = {"docs/ROW.md": "state: DONE: PR 7\n"}


def runner(calls, fail=(), said="", seen=None):
    """A stand-in for git and `fieldkit ship push`: it makes and removes the worktree folder as git would."""
    def run(*a, cwd=None):
        calls.append(a)
        if a[:3] == ("git", "worktree", "add") and "add" not in fail:
            (Path(a[5]) / "docs").mkdir(parents=True)
            (Path(a[5]) / "docs" / "ROW.md").write_text("state: OPEN\n", encoding="utf-8")
        if a[:2] == ("git", "add") and seen is not None:
            seen.append((Path(cwd) / "docs" / "ROW.md").read_text(encoding="utf-8"))
        if a[:3] == ("git", "worktree", "remove"):
            shutil.rmtree(a[4], ignore_errors=True)
        bad = any(w in a for w in fail)
        out = " M docs/ROW.md" if a[:2] == ("git", "status") else (said if bad else "")
        return types.SimpleNamespace(returncode=1 if bad else 0, stdout=out, stderr="")
    return run


def test_a_folder_an_earlier_run_left_refuses_nothing(tmp_path):
    (tmp_path / "plan-flip").mkdir()                     # what the run of 2026-12-15 left behind
    calls = []
    ok, line = keeper.flip_pr(runner(calls), FILES, ["G1", "G2"], STAMP, root=tmp_path)
    assert ok and line == "PR opened: Plan: G1, G2 DONE by their merged PRs"
    assert ("git", "worktree", "add", "-b", "plan/flip-" + STAMP, str(tmp_path / ("plan-flip-" + STAMP) / "wt"), "origin/main") in calls


def test_the_plan_text_is_written_in_the_scratch_worktree_before_the_commit(tmp_path):
    seen = []
    assert keeper.flip_pr(runner([], seen=seen), FILES, ["G1"], STAMP, root=tmp_path)[0]
    assert seen == ["state: DONE: PR 7\n"]


def test_the_folder_is_gone_after_a_pushed_pull_request(tmp_path):
    calls = []
    assert keeper.flip_pr(runner(calls), FILES, ["G1"], STAMP, root=tmp_path)[0]
    wt = str(tmp_path / ("plan-flip-" + STAMP) / "wt")
    assert ("git", "worktree", "remove", "--force", wt) in calls       # git forgets the worktree too
    assert not (tmp_path / ("plan-flip-" + STAMP)).exists()
    assert keeper.flip_pr(runner([]), FILES, ["G1"], STAMP, root=tmp_path)[0]   # the same name is free again


def test_the_folder_is_gone_after_a_refused_push_and_the_reason_is_said(tmp_path):
    calls = []
    ok, line = keeper.flip_pr(runner(calls, fail=("push",), said="REFUSED: main is red"), FILES, ["G1"], STAMP, root=tmp_path)
    assert not ok and line == "ship push: REFUSED: main is red"
    assert not (tmp_path / ("plan-flip-" + STAMP)).exists()


def test_a_refusal_git_prints_on_its_output_is_said(tmp_path):
    ok, line = keeper.flip_pr(runner([], fail=("add",), said="fatal: a branch named 'plan/flip' already exists"),
                              FILES, ["G1"], STAMP, root=tmp_path)
    assert not ok and line.startswith("worktree: ") and "already exists" in line
    assert not (tmp_path / ("plan-flip-" + STAMP)).exists()


def test_a_scratch_root_that_cannot_be_used_is_said_with_its_reason(tmp_path):
    held = tmp_path / "root"
    held.write_text("a file where the scratch root should be", encoding="utf-8")
    calls = []
    ok, line = keeper.flip_pr(runner(calls), FILES, ["G1"], STAMP, root=held)
    assert not ok and line.startswith("no scratch folder: ") and len(line) > len("no scratch folder: ")
    assert calls == []                                   # nothing was started without a folder
