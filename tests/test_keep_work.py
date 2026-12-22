"""G17.71 first stage: a kept job folder's unmerged commits and uncommitted changes are written to state before any
folder is removed. Nothing is pushed, nothing is deleted by keep_work itself."""
import subprocess
from pathlib import Path

from fieldkit.lifecycle import worktrees


def _git(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=job", *a],
                   cwd=str(cwd), check=True, capture_output=True, text=True)


def _job_tree(tmp_path):
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    main = tmp_path / "main"
    _git(tmp_path, "clone", str(origin), str(main))
    (main / "a.txt").write_text("one\n", encoding="utf-8")
    _git(main, "add", "a.txt")
    _git(main, "commit", "-m", "base")
    _git(main, "push", "origin", "main")
    wt = tmp_path / (worktrees.PREFIX + "T-KEEP")
    _git(main, "worktree", "add", "--detach", str(wt), "HEAD")
    (wt / "b.txt").write_text("unmerged\n", encoding="utf-8")
    _git(wt, "add", "b.txt")
    _git(wt, "commit", "-m", "work not in main")
    (wt / "a.txt").write_text("uncommitted\n", encoding="utf-8")
    return wt


def test_keep_work_writes_bundle_patch_and_restore(tmp_path):
    wt = _job_tree(tmp_path)
    out = tmp_path / "kept"
    d, names = worktrees.keep_work(wt, out)
    assert d is not None, names
    assert "T-KEEP.bundle" in names and "T-KEEP.patch" in names and "RESTORE.txt" in names
    bundle = Path(d) / "T-KEEP.bundle"
    assert bundle.is_file() and bundle.stat().st_size > 0
    _git(tmp_path, "bundle", "verify", str(bundle))           # the bundle is a real, complete bundle
    assert "uncommitted" in (Path(d) / "T-KEEP.patch").read_text(encoding="utf-8")
    assert "fieldkit ship push --auto" in (Path(d) / "RESTORE.txt").read_text(encoding="utf-8")
    assert wt.is_dir()                                         # keep_work deletes nothing


def test_keep_work_says_so_when_nothing_is_left(tmp_path):
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    main = tmp_path / "main"
    _git(tmp_path, "clone", str(origin), str(main))
    (main / "a.txt").write_text("one\n", encoding="utf-8")
    _git(main, "add", "a.txt")
    _git(main, "commit", "-m", "base")
    _git(main, "push", "origin", "main")
    wt = tmp_path / (worktrees.PREFIX + "T-CLEAN")
    _git(main, "worktree", "add", "--detach", str(wt), "origin/main")
    d, why = worktrees.keep_work(wt, tmp_path / "kept")
    assert d is None and "nothing" in why
