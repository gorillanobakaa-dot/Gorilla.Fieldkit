"""G17.71 first stage: a kept job folder's unmerged commits and uncommitted changes are written to state before any
folder is removed. Nothing is pushed, nothing is deleted by keep_work itself."""
import subprocess
from pathlib import Path

from fieldkit.lifecycle import worktrees
from fieldkit.lifecycle.worktrees import reap as real_reap   # before conftest stubs it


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
    _git(wt, "bundle", "verify", str(bundle))           # the bundle is a real, complete bundle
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


# ---- round 2: complete, restorable, written once, reason unchanged ----------------------------------------------

def _git_out(cwd, *a):
    return subprocess.run(["git", *a], cwd=str(cwd), check=True, capture_output=True, text=True).stdout.strip()


def _plain(tmp_path, name="T-R2"):
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    main = tmp_path / "main"
    _git(tmp_path, "clone", str(origin), str(main))
    (main / "a.txt").write_bytes("caf\u00e9 \u0219\nline two\n".encode("utf-8"))      # LF line ends, letters outside cp1252
    _git(main, "add", "a.txt")
    _git(main, "commit", "-m", "base")
    _git(main, "push", "origin", "main")
    wt = tmp_path / (worktrees.PREFIX + name)
    _git(main, "worktree", "add", "--detach", str(wt), "HEAD")
    return main, wt


def test_patch_applies_in_a_fresh_clone_with_the_same_bytes(tmp_path):
    main, wt = _plain(tmp_path)
    changed = "caf\u00e9 \u0219 changed\nline two\n".encode("utf-8")
    (wt / "a.txt").write_bytes(changed)
    d, names = worktrees.keep_work(wt, tmp_path / "kept")
    assert d is not None and "T-R2.patch" in names, names
    patch = Path(d) / "T-R2.patch"
    assert b"\r\n" not in patch.read_bytes()
    fresh = tmp_path / "fresh"
    _git(tmp_path, "clone", str(tmp_path / "origin.git"), str(fresh))
    _git(fresh, "apply", str(patch))
    assert (fresh / "a.txt").read_bytes() == changed


def test_new_files_are_kept_and_ignored_files_are_not(tmp_path):
    main, wt = _plain(tmp_path)
    (wt / "new").mkdir()
    (wt / "new" / "x.txt").write_bytes(b"new\r\nwork\xc8\x99\n")
    (wt / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (wt / "skip.log").write_text("noise\n", encoding="utf-8")
    d, names = worktrees.keep_work(wt, tmp_path / "kept")
    assert d is not None and "untracked" in names, names
    assert (Path(d) / "untracked" / "new" / "x.txt").read_bytes() == b"new\r\nwork\xc8\x99\n"
    assert not (Path(d) / "untracked" / "skip.log").exists()
    assert "untracked" in (Path(d) / "RESTORE.txt").read_text(encoding="utf-8")
    assert _git_out(wt, "diff", "--cached", "--name-only") == "" and _git_out(wt, "stash", "list") == ""


def test_the_same_work_is_not_written_again(tmp_path):
    main, wt = _plain(tmp_path)
    (wt / "b.txt").write_text("x\n", encoding="utf-8")
    _git(wt, "add", "b.txt")
    _git(wt, "commit", "-m", "work")
    (wt / "c.txt").write_text("new\n", encoding="utf-8")
    calls = []

    def counting(cmd, **kw):
        calls.append(list(cmd))
        return worktrees.fkproc.run(cmd, **kw)
    d, first = worktrees.keep_work(wt, tmp_path / "kept", run=counting)
    assert any("bundle" in c for c in calls)
    calls.clear()
    d2, second = worktrees.keep_work(wt, tmp_path / "kept", run=counting)
    assert second == first and d2 == d
    assert not any("bundle" in c for c in calls)
    (wt / "d.txt").write_text("more\n", encoding="utf-8")
    _git(wt, "add", "d.txt")
    _git(wt, "commit", "-m", "more work")
    calls.clear()
    worktrees.keep_work(wt, tmp_path / "kept", run=counting)
    assert any("bundle" in c and "create" in c for c in calls)


def test_two_stopped_folders_give_the_same_reason_text(tmp_path, monkeypatch):
    import json
    from fieldkit.lifecycle import tasks
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    main, wt1 = _plain(tmp_path, "T-1-a")
    wt2 = tmp_path / (worktrees.PREFIX + "T-2-b")
    _git(main, "worktree", "add", "--detach", str(wt2), "HEAD")
    for wt, n in ((wt1, "one"), (wt2, "two")):
        (wt / f"{n}.txt").write_text(n + "\n", encoding="utf-8")
        _git(wt, "add", "-A")
        _git(wt, "commit", "-m", n)
        Path(str(wt) + ".json").write_text(json.dumps({"pid": 99}), encoding="utf-8")
    (tmp_path / "lc").mkdir(exist_ok=True)
    with open(tasks.ledger_path(), "a", encoding="utf-8", newline="\n") as fh:
        for t in ("T-1-a", "T-2-b"):
            fh.write(json.dumps({"id": t, "status": "failed"}) + "\n")
    r = real_reap(main, root=tmp_path, alive=lambda pid: False)
    why = {Path(p).name: w for p, w in r["kept"]}
    assert why.get(wt1.name) and why.get(wt1.name) == why.get(wt2.name) and "(" not in why[wt1.name], repr(r)
    assert {Path(p).name for p in r["kept_work"]} == {wt1.name, wt2.name}, repr(r)
    assert all(v["dir"] for v in r["kept_work"].values())
