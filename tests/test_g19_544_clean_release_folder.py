"""G19.544: the release stages read only what git would publish, and start from a clean folder."""
import subprocess
from pathlib import Path

from fieldkit.build import failure_checks
from fieldkit.emerge import cleanfolder

ROLLING_LINE = "curl https://example.org/x/releases/download/latest/a.zip\n"


def _git(d, *a):
    subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                   capture_output=True)


def _repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "ok.md").write_text("fine\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "one")
    nested = root / ".claude" / "worktrees" / "old"
    nested.parent.mkdir(parents=True)
    _git(root, "worktree", "add", "--detach", str(nested), "HEAD")
    (nested / "bad.md").write_text(ROLLING_LINE, encoding="utf-8")
    return root


def test_rolling_scan_ignores_a_nested_work_folder(tmp_path):
    root = _repo(tmp_path)
    assert (root / ".claude/worktrees/old/bad.md").is_file()          # the case is there
    assert failure_checks.rolling_url({"root": str(root)}) == []
    (root / "ok.md").write_text(ROLLING_LINE, encoding="utf-8")
    assert len(failure_checks.rolling_url({"root": str(root)})) == 1  # a tracked line is still found


def test_a_folder_that_is_no_repository_is_read_whole(tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.md").write_text(ROLLING_LINE, encoding="utf-8")
    assert len(failure_checks.rolling_url({"root": str(tmp_path / "d")})) == 1


def test_clean_folder_is_made_at_the_same_commit_when_clutter_stands(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    (root / "untracked").mkdir()
    (root / "untracked" / "f.txt").write_text("x", encoding="utf-8")
    from fieldkit import scratch
    monkeypatch.setattr(scratch, "root", lambda: tmp_path / "scratch")
    found = cleanfolder.clutter(root)
    assert ".claude/worktrees/old/" in found and "untracked/" in found
    said = []
    work = Path(cleanfolder.clean_folder(root, say=said.append))
    assert (work / "ok.md").is_file() and not (work / ".claude").exists()
    assert cleanfolder.clutter(work) == [] and "clean work folder" in said[0]


def test_a_clean_tree_has_no_clutter(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "a").write_text("a", encoding="utf-8")
    assert cleanfolder.clutter(root) == []


def test_findings_outside_the_tracked_tree_are_clutter_not_the_release(tmp_path):
    root = _repo(tmp_path)
    out = root / ".claude" / "worktrees" / "old" / "bad.md"
    tail = f"stored check rolling-url: x\n  found: {out}:1 downloads from a rolling tag: y"
    assert cleanfolder.outside_tree(root, tail) == [".claude/worktrees/old/bad.md"]
    both = tail + f"\n  found: {root / 'ok.md'}:1 downloads from a rolling tag: y"
    assert cleanfolder.outside_tree(root, both) == []                  # one tracked finding: a real failure
    assert cleanfolder.outside_tree(root, "no findings here") == []
