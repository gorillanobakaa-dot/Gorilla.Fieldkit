"""G17.71: keep_work keeps AND proves the work of a job folder; reap removes a kept folder only when the owner allowed it."""
import json
import shlex
import subprocess
import sys
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.lifecycle import worktrees

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

real_reap = worktrees.reap                                           # conftest stubs reap for every test


def _g(d, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false",
                           "-C", str(d), *a], check=True, capture_output=True, text=True).stdout.strip()


def _w(path, text):
    """LF on every system, so the bytes compared are the bytes written."""
    path.write_bytes(text.encode("utf-8"))


def _hub(tmp_path):
    hub = tmp_path / "hub.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(hub)], check=True)
    co = tmp_path / "checkout"
    subprocess.run(["git", "clone", "-q", str(hub), str(co)], check=True, capture_output=True)
    _g(co, "config", "core.autocrlf", "true")                         # the default of Git for Windows
    _w(co / ".gitignore", "state/\n__pycache__/\n*.pyc\nnode_modules/\n")
    (co / "a.txt").write_bytes(b"one\nline\n")
    _w(co / "gone.txt", "gone\n")
    _g(co, "add", "-A")
    _g(co, "commit", "-qm", "one")
    _g(co, "push", "-q", "origin", "HEAD:main")
    _g(co, "fetch", "-q", "origin")
    return co


def _job(tmp_path, name="job"):
    co = _hub(tmp_path)
    wt = tmp_path / name
    _g(co, "worktree", "add", "-q", "-b", "feat/x", str(wt))
    _w(wt / "c.txt", "committed\n")
    _g(wt, "add", "-A")
    _g(wt, "commit", "-qm", "job")                                    # a commit not on origin
    (wt / "a.txt").write_bytes("caf\u00e9\nsecond\n".encode("utf-8"))    # changed, LF, non-ASCII
    (wt / "sub").mkdir()
    _w(wt / "sub" / "new.txt", "fresh\n")                    # new file in a new folder
    (wt / "state").mkdir()
    (wt / "state" / "note.md").write_text("ignored note\n")           # ignored, kept
    (wt / "node_modules").mkdir()
    (wt / "node_modules" / "m.js").write_text("cache\n")                # a cache folder, dropped
    (wt / "top.pyc").write_bytes(b"\0\2")                              # a cache file, dropped
    (wt / "__pycache__").mkdir()
    (wt / "__pycache__" / "x.pyc").write_bytes(b"\0\1")               # a cache, dropped
    return co, wt


def _files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in Path(root).rglob("*")
            if p.is_file() and ".git" not in p.relative_to(root).parts}


def _restore(tmp_path, k, co, wt):
    """Run the numbered lines of RESTORE.txt against a fresh clone -> the folder they make."""
    fresh, new = tmp_path / "fresh", tmp_path / "restored"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "hub.git"), str(fresh)], check=True, capture_output=True)
    _g(fresh, "config", "core.autocrlf", "true")                      # the lines must not depend on this setting
    for line in (k / "RESTORE.txt").read_text(encoding="utf-8").splitlines():
        if line[:1].isdigit():
            cmd = line.split(". ", 1)[1].replace(co.as_posix(), fresh.as_posix()).replace(wt.as_posix(), new.as_posix())
            argv = shlex.split(cmd)
            assert argv[0] in ("git", "python")
            subprocess.run([sys.executable if argv[0] == "python" else "git", *argv[1:]], check=True, capture_output=True)
    return new


def _counting(log):
    def run(cmd, **kw):
        log.append(cmd)
        return fkproc.run(cmd, **kw)
    return run


def test_the_kept_work_restores_every_file_in_a_fresh_clone(tmp_path):
    co, wt = _job(tmp_path)
    k, why = worktrees.keep_work(wt, co, "T-1", dest=tmp_path / "kept", base="refs/remotes/origin/main")
    assert why == "" and k is not None
    kept = json.loads((k / "KEPT.json").read_text())
    assert kept["proved"] is True and kept["ahead"] == 1
    assert "Limit:" in (k / "RESTORE.txt").read_text(encoding="utf-8")   # what the proof cannot see is said
    new = _restore(tmp_path, k, co, wt)
    old, got = _files(wt), _files(new)
    for c in ("__pycache__/x.pyc", "node_modules/m.js", "top.pyc"):
        old.pop(c)
        assert c not in got
    assert got == old and got["a.txt"] == "caf\u00e9\nsecond\n".encode("utf-8")


def test_a_second_call_with_nothing_changed_makes_no_bundle_call_and_a_new_commit_does(tmp_path):
    co, wt = _job(tmp_path)
    log = []
    run = _counting(log)
    dest = tmp_path / "kept"
    assert worktrees.keep_work(wt, co, "T-1", run=run, dest=dest, base="refs/remotes/origin/main")[0]
    n = sum("bundle" in c for c in log)
    assert n >= 1
    assert worktrees.keep_work(wt, co, "T-1", run=run, dest=dest, base="refs/remotes/origin/main")[0]
    assert sum("bundle" in c for c in log) == n
    _g(wt, "add", "-A")
    _g(wt, "commit", "-qm", "more")
    assert worktrees.keep_work(wt, co, "T-1", run=run, dest=dest, base="refs/remotes/origin/main")[0]
    assert sum("bundle" in c for c in log) > n


def test_a_failed_bundle_writes_no_kept_json_and_the_next_call_keeps(tmp_path):
    co, wt = _job(tmp_path)
    dest = tmp_path / "kept"
    def bad(cmd, **kw):
        if "bundle" in cmd and "create" in cmd:
            return subprocess.CompletedProcess(cmd, 128, b"", b"disk full")
        return fkproc.run(cmd, **kw)
    k, why = worktrees.keep_work(wt, co, "T-1", run=bad, dest=dest, base="refs/remotes/origin/main")
    assert k is None and "bundle" in why and not (dest / "T-1" / "KEPT.json").exists()
    k, why = worktrees.keep_work(wt, co, "T-1", dest=dest, base="refs/remotes/origin/main")
    assert k and (k / "work.bundle").is_file() and (k / "KEPT.json").is_file()
    _g(wt, "add", "-A")
    _g(wt, "commit", "-qm", "more")                                   # new work; the bundle fails again
    k, why = worktrees.keep_work(wt, co, "T-1", run=bad, dest=dest, base="refs/remotes/origin/main")
    assert k is None and not (dest / "T-1" / "KEPT.json").exists()    # the old proof is gone first


def test_a_bundle_that_does_not_name_the_head_is_refused(tmp_path):
    co, wt = _job(tmp_path)
    def other(cmd, **kw):
        if "list-heads" in cmd:
            return subprocess.CompletedProcess(cmd, 0, b"0" * 40 + b" HEAD\n", b"")
        return fkproc.run(cmd, **kw)
    k, why = worktrees.keep_work(wt, co, "T-1", run=other, dest=tmp_path / "kept", base="refs/remotes/origin/main")
    assert k is None and "bundle" in why and not (tmp_path / "kept" / "T-1" / "KEPT.json").exists()


def test_a_deleted_file_leaves_no_old_patch_and_the_restore_does_not_bring_it_back(tmp_path):
    co, wt = _job(tmp_path)
    dest = tmp_path / "kept"
    k, _ = worktrees.keep_work(wt, co, "T-1", dest=dest, base="refs/remotes/origin/main")
    assert (k / "work.patch").is_file()
    _g(wt, "checkout", "-q", "--", ".")
    (wt / "sub" / "new.txt").unlink()
    (wt / "state" / "note.md").unlink()
    (wt / "gone.txt").unlink()
    k, why = worktrees.keep_work(wt, co, "T-1", dest=dest, base="refs/remotes/origin/main")
    assert k, why
    patch = (k / "work.patch").read_text(encoding="utf-8")
    assert "new.txt" not in patch and "gone.txt" in patch and "deleted file" in patch
    assert not (k / "ignored").exists()
    new = _restore(tmp_path, k, co, wt)
    assert (new / "c.txt").is_file() and not (new / "gone.txt").exists() and not (new / "sub" / "new.txt").exists()


def _edit_again(wt):
    _w(wt / "a.txt", "EDITED AGAIN\n")                                 # already changed: git status reads the same
    _w(wt / "sub" / "new.txt", "NEW AGAIN\n")                          # already untracked: the same


def test_a_second_edit_of_the_same_files_is_kept(tmp_path):
    co, wt = _job(tmp_path)
    _w(wt / "sub" / "caf\u00e9 1.txt", "odd name\n")                    # a name git quotes without -z
    kw = {"dest": tmp_path / "kept", "base": "refs/remotes/origin/main"}
    assert worktrees.keep_work(wt, co, "T-1", **kw)[0]
    before = _g(wt, "status", "--porcelain", "--untracked-files=all")
    _edit_again(wt)
    _w(wt / "sub" / "caf\u00e9 1.txt", "ODD AGAIN\n")
    assert _g(wt, "status", "--porcelain", "--untracked-files=all") == before
    k, why = worktrees.keep_work(wt, co, "T-1", **kw)
    assert k, why
    patch = (k / "work.patch").read_text(encoding="utf-8")
    assert "EDITED AGAIN" in patch and "NEW AGAIN" in patch and "ODD AGAIN" in patch


def test_a_kept_file_that_went_missing_is_written_again(tmp_path):
    co, wt = _job(tmp_path)
    kw = {"dest": tmp_path / "kept", "base": "refs/remotes/origin/main"}
    k, _ = worktrees.keep_work(wt, co, "T-1", **kw)
    for name in ("RESTORE.txt", "work.bundle", "work.patch", "ignored/state/note.md"):
        (k / name).unlink()
        assert worktrees.keep_work(wt, co, "T-1", **kw)[0] and (k / name).is_file(), name


def test_commits_whose_branch_left_origin_are_bundled(tmp_path):
    co, wt = _job(tmp_path)
    _g(wt, "push", "-q", "origin", "feat/x")
    k, _ = worktrees.keep_work(wt, co, "T-1", dest=tmp_path / "kept")
    assert k and not (k / "work.bundle").exists()                      # origin has the commit
    _g(wt, "push", "-q", "origin", "--delete", "feat/x")
    k, _ = worktrees.keep_work(wt, co, "T-1", dest=tmp_path / "kept")
    assert k and (k / "work.bundle").is_file()                         # now only this computer has it


def test_kept_json_is_written_last(tmp_path, monkeypatch):
    co, wt = _job(tmp_path)
    real = Path.write_text
    def full(self, *a, **k):
        if self.name == "RESTORE.txt":
            raise OSError("disk full")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "write_text", full)
    k, why = worktrees.keep_work(wt, co, "T-1", dest=tmp_path / "kept", base="refs/remotes/origin/main")
    assert k is None and "disk full" in why and not (tmp_path / "kept" / "T-1" / "KEPT.json").exists()


def test_a_folder_with_a_git_repository_inside_stays(tmp_path):
    co, wt = _job(tmp_path)
    inner = wt / "inner"
    inner.mkdir()
    _g(inner, "init", "-q")
    (inner / "f.txt").write_text("x\n")
    _g(inner, "add", "-A")
    _g(inner, "commit", "-qm", "i")
    dest = tmp_path / "kept"
    k, why = worktrees.keep_work(wt, co, "T-1", dest=dest, base="refs/remotes/origin/main")
    assert k is None and "another git repository" in why and not (dest / "T-1" / "KEPT.json").exists()
    assert wt.exists()


def test_a_patch_that_does_not_rebuild_the_tree_is_refused(tmp_path):
    co, wt = _job(tmp_path)
    dest = tmp_path / "kept"
    def noop(cmd, **kw):
        if "apply" in cmd:
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        return fkproc.run(cmd, **kw)
    k, why = worktrees.keep_work(wt, co, "T-1", run=noop, dest=dest, base="refs/remotes/origin/main")
    assert k is None and "does not rebuild" in why and not (dest / "T-1" / "KEPT.json").exists()


def _reap(co, tmp_path, wt, **kw):
    root = wt.parent
    named = root / "wt-job-T-1-a"
    if not named.exists():
        _g(co, "worktree", "move", str(wt), str(named))
    return named, real_reap(co, root=root, alive=lambda pid: False, state=lambda t, a, p: "stopped",
                                 log=tmp_path / "log.jsonl", mark=tmp_path / "mark", keep_dest=tmp_path / "kept", **kw)


def test_reap_leaves_a_kept_folder_unless_the_setting_allows(tmp_path):
    co, wt = _job(tmp_path)
    named, r = _reap(co, tmp_path, wt, remove_kept=False)
    assert r["removed"] == [] and named.exists()
    assert r["kept"] and r["kept"][0][1] == worktrees.KEPT_STAYS
    assert r["kept_work"] and (tmp_path / "kept" / "T-1-a" / "KEPT.json").is_file()
    co2, wt2 = _job(tmp_path / "two")
    named2, r2 = _reap(co2, tmp_path / "two", wt2, remove_kept=False)
    assert r2["kept"][0][1] == r["kept"][0][1]                          # the same words for every such folder
    _edit_again(named)                                                 # work done after the first keep
    named, r = _reap(co, tmp_path, wt, remove_kept=True)
    assert [Path(p).name for p in r["removed"]] == [named.name] and not named.exists()
    patch = (tmp_path / "kept" / "T-1-a" / "work.patch").read_text(encoding="utf-8")
    assert "EDITED AGAIN" in patch and "NEW AGAIN" in patch            # nothing went that was not kept
    restore = str(tmp_path / "kept" / "T-1-a" / "RESTORE.txt")
    assert "its work is on" not in r["told"][0] and restore in r["told"][0]
    row = json.loads((tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert row["restore_txt"] == restore and restore in row["restore"]


def test_the_setting_is_off_when_nothing_says_so(monkeypatch):
    from fieldkit.core import settings
    monkeypatch.setattr(settings, "local_settings", lambda: {})
    assert worktrees.remove_kept_work_allowed() is False
    monkeypatch.setattr(settings, "local_settings", lambda: {"lifecycle": {"remove_kept_work": True}})
    assert worktrees.remove_kept_work_allowed() is True


# ---- the cases of the first version on main, for this keep_work -------------------------------------------------

def test_a_folder_with_no_work_of_its_own_keeps_no_bundle_and_no_patch(tmp_path):
    co = _hub(tmp_path)
    wt = tmp_path / "clean"
    _g(co, "worktree", "add", "-q", "--detach", str(wt), "origin/main")
    k, why = worktrees.keep_work(wt, co, "T-1", dest=tmp_path / "kept", base="refs/remotes/origin/main")
    assert k, why
    assert sorted(p.name for p in k.iterdir()) == ["KEPT.json", "RESTORE.txt"]
    assert sorted(_files(_restore(tmp_path, k, co, wt))) == sorted(_files(wt))


def test_windows_line_ends_come_back_when_git_stores_them(tmp_path):
    co, wt = _job(tmp_path)
    _g(co, "config", "core.autocrlf", "false")                         # the case RESTORE.txt does not limit
    (wt / "crlf.txt").write_bytes(b"new\r\nwork\xc8\x99\n")
    k, why = worktrees.keep_work(wt, co, "T-1", dest=tmp_path / "kept", base="refs/remotes/origin/main")
    assert k, why
    assert (_restore(tmp_path, k, co, wt) / "crlf.txt").read_bytes() == b"new\r\nwork\xc8\x99\n"


def test_keep_work_stages_and_deletes_nothing_in_the_folder(tmp_path):
    co, wt = _job(tmp_path)
    before, status = _files(wt), _g(wt, "status", "--porcelain")
    assert worktrees.keep_work(wt, co, "T-1", dest=tmp_path / "kept", base="refs/remotes/origin/main")[0]
    assert _files(wt) == before and _g(wt, "status", "--porcelain") == status
    assert _g(wt, "diff", "--cached", "--name-only") == "" and _g(wt, "stash", "list") == ""


def test_the_pass_reads_the_ledger_and_writes_down_where_the_work_is(tmp_path, monkeypatch):
    from fieldkit.core import settings
    from fieldkit.lifecycle import tasks
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setattr(settings, "local_settings", lambda: {})        # nothing says so: the removal is off
    monkeypatch.setattr(worktrees, "reap", real_reap)
    (tmp_path / "lc").mkdir()
    co = _hub(tmp_path)
    folders = []
    for t in ("T-1-a", "T-2-b"):
        wt = tmp_path / (worktrees.PREFIX + t)
        _g(co, "worktree", "add", "-q", "--detach", str(wt))
        _w(wt / "work.txt", t + "\n")
        _g(wt, "add", "-A")
        _g(wt, "commit", "-qm", t)
        Path(str(wt) + ".json").write_text(json.dumps({"pid": 99}), encoding="utf-8")
        with open(tasks.ledger_path(), "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"id": t, "status": "failed"}) + "\n")
        folders.append(wt)
    last = tmp_path / "last.json"
    r = worktrees.reap_everywhere(co, root=tmp_path, last=last, lock=tmp_path / "lock", alive=lambda pid: False,
                                  mark=tmp_path / "mark")
    assert r["removed"] == [] and all(f.is_dir() for f in folders), repr(r)
    said = json.loads(last.read_text(encoding="utf-8"))
    assert said["kept_why"] == {worktrees._why(worktrees.KEPT_STAYS): 2}, said
    assert {Path(p).name for p in said["kept_work"]} == {f.name for f in folders}
    assert all((Path(d) / "KEPT.json").is_file() for d in said["kept_work"].values())
