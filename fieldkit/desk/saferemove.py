"""A git worktree whose work is safe on GitHub is DELETED, so its disk space comes back (plan W3).

Owner, 2026-12-11 12:12: "Yes, delete directly". The one change to "local deletes go to the Recycle Bin" besides the
scratch root: moving a folder into a bin frees nothing, and small computers fill up on months-long runs.

`fieldkit size recycle --whole-folder PATH` (fk rm) comes here first. A folder is deleted directly only when ALL hold:
it is a registered worktree (never the main checkout), nothing in it is changed or untracked (ignored files excepted),
its commit is on origin, no stash belongs to it, and nothing about it is unusual (locked, half-done rebase, another
repository inside). Anything else, and anything that is not a worktree, goes to the Recycle Bin as before, and the
failed condition is said. Every doubt, and every git error, is a "no".

Also here: one removal at a time on the whole computer, and a plain note when Windows Explorer restarted meanwhile.
"""
import contextlib
import json
import os
import re
import stat
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc

HALF_DONE = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG")
WAIT_S = 30 * 60
#: flags of `size recycle` that take a value
VALUED = ("--plan-files", "--plan-bytes", "-j", "--threads")


def _git(cwd, *a, run=fkproc.run, timeout=300):
    """-> (exit code, stdout when 0 else the error). Never raises."""
    try:
        r = run(["git", "-C", str(cwd), "-c", "core.longpaths=true", *a], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout)
    except Exception as e:  # noqa: BLE001 - no answer from git is never a yes
        return 1, str(e)
    return r.returncode, (r.stdout if r.returncode == 0 else (r.stderr or r.stdout)).strip()


def _same(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _inside(child, parent):
    c, p = os.path.normcase(os.path.realpath(child)), os.path.normcase(os.path.realpath(parent))
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def _is_link(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)     # 0x400: reparse point


def survey(root):
    """-> (bytes of the files, [folder links], another repository inside or None). A link is never followed."""
    total, links, nested, todo = 0, [], None, [str(root)]
    while todo:
        folder = todo.pop()
        with os.scandir(folder) as entries:
            for e in entries:
                st = e.stat(follow_symlinks=False)
                if e.name == ".git" and folder != str(root):
                    nested = folder
                if _is_link(st):
                    if os.path.isdir(e.path):
                        links.append(e.path)
                elif stat.S_ISDIR(st.st_mode):
                    todo.append(e.path)
                else:
                    total += st.st_size
    return total, links, nested


def assess(path, run=fkproc.run, fetch=True, unsaved_ok=False):
    """-> (facts, None) when `path` may be deleted directly; (None, why) when it is a checkout that may not;
    (None, None) when it is no git checkout at all."""
    p = Path(path)
    try:
        if not p.is_dir() or _is_link(os.lstat(p)) or not os.path.lexists(p / ".git"):
            return None, None
    except OSError:
        return None, None
    p = p.resolve()
    if (p / ".git").is_dir():
        return None, "it is a main checkout, not a worktree"
    rc, out = _git(p, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir", "--git-common-dir", run=run)
    if rc != 0 or len(out.splitlines()) != 3:
        return None, f"git cannot read it ({out[:120]})"
    top, gitdir, common = out.splitlines()
    if not _same(top, p) or not _same(Path(gitdir).parent, Path(common) / "worktrees"):
        return None, "it is not a registered worktree"
    main = Path(common).parent
    rc, listing = _git(main, "worktree", "list", "--porcelain", run=run)
    block = next((b for b in listing.split("\n\n")
                  if b.startswith("worktree ") and _same(b.splitlines()[0][9:], p)), None) if rc == 0 else None
    if block is None:
        return None, "git does not list it as a worktree"
    if any(line.split(" ")[0] == "locked" for line in block.splitlines()):
        return None, "it is locked (git worktree lock)"
    if _inside(os.getcwd(), p):
        return None, "this command is running inside it; run it from another folder"
    rc, dirty = _git(p, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none", run=run)
    if rc != 0 or (dirty and not unsaved_ok):          # unsaved_ok: the caller has written the changes to a patch first
        return None, f"it has uncommitted changes or untracked files ({dirty.splitlines()[0][:100] if dirty else '?'})"
    rc, index = _git(p, "ls-files", "-v", run=run)
    if rc != 0 or any(line[:1].islower() or line[:1] == "S" for line in index.splitlines()):
        return None, "some files are hidden from git status (assume-unchanged or skip-worktree)"
    if any((Path(gitdir) / n).exists() for n in HALF_DONE):
        return None, "a rebase, merge, cherry-pick or bisect is not finished"
    rc, head = _git(p, "rev-parse", "HEAD", run=run)
    if rc != 0:
        return None, "it has no commit to compare with GitHub"
    if fetch:
        rc, why = _git(main, "fetch", "--quiet", "--prune", "origin", run=run)
        if rc != 0:
            return None, f"origin (GitHub) could not be asked, so nothing proves the work is there ({why[:100]})"
    rc, refs = _git(main, "for-each-ref", "--contains", head, "--format=%(refname)", "refs/remotes/origin", run=run)
    on = [r[len("refs/remotes/"):] for r in refs.splitlines() if not r.endswith("/HEAD")] if rc == 0 else []
    if not on and not unsaved_ok:                       # unsaved_ok: the caller has bundled the commits first
        return None, f"commit {head[:10]} is not on origin yet (not pushed)"
    rc, branch = _git(p, "symbolic-ref", "-q", "--short", "HEAD", run=run)
    branch = branch if rc == 0 else ""
    rc, stashes = _git(main, "stash", "list", "--format=%P%x09%gs", run=run)
    if rc != 0:
        return None, "the stash list could not be read"
    for line in stashes.splitlines():
        parents, _, subject = line.partition("\t")
        if parents.split(" ")[0] == head or (branch and re.match(rf"(WIP on|On) {re.escape(branch)}:", subject)):
            return None, "a stash belongs to it"
    try:
        size, links, nested = survey(p)
    except OSError as e:
        return None, f"part of it cannot be read ({e})"
    if nested:
        return None, f"another git repository is inside it ({nested})"
    ref = next((r for r in (f"origin/{branch}", "origin/main") if r in on), on[0] if on else head)
    rc, url = _git(main, "remote", "get-url", "origin", run=run)
    return {"path": str(p), "main": str(main), "bytes": size, "links": links, "ref": ref,
            "where": "GitHub" if rc == 0 and "github.com" in url else "origin"}, None


def human(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024


def told(f, kept_at=None):
    if kept_at:                                       # the commit alone is not all of the work: never call it safe there
        return (f"deleted worktree {f['path']} ({human(f['bytes'])} freed). Its work may not all be on {f['where']}; "
                f"it is kept in {kept_at}. To bring it back, run the lines in {Path(kept_at) / 'RESTORE.txt'}")
    return (f"deleted worktree {f['path']} ({human(f['bytes'])} freed; its work is on {f['where']} at {f['ref']}). "
            f"To bring it back: git -C \"{f['main']}\" worktree add \"{f['path']}\" {f['ref']}")


def save_orphan(facts, run=fkproc.run):
    """G19.155: a commit of the folder that no branch holds (local or on GitHub) gets the local branch kept/<folder>
    before the folder goes. -> (branch or "", error or ""); an error stops the delete, git's silence is never a yes."""
    p = Path(facts["path"])
    rc, head = _git(p, "rev-parse", "HEAD", run=run)
    if rc != 0:
        return "", f"could not read HEAD of {p}: {head[:150]}"
    rc, held = _git(facts["main"], "branch", "--all", "--contains", head, run=run)
    if rc != 0:
        return "", f"could not ask which branches hold {head[:10]}: {held[:150]}"
    if held.strip():
        return "", ""
    name = "kept/" + re.sub(r"[^A-Za-z0-9._-]+", "-", p.name).strip("-")
    rc, have = _git(facts["main"], "rev-parse", "--verify", "--quiet", f"refs/heads/{name}", run=run)
    if rc == 0 and have.strip() != head:                # an earlier kept/ branch holds other work: never move it
        name += "-" + head[:8]
    rc, err = _git(facts["main"], "branch", name, head, run=run)
    if rc != 0 and _git(facts["main"], "rev-parse", f"refs/heads/{name}", run=run) == (0, head):
        rc = 0                                          # the same commit is already named so
    return (name, "") if rc == 0 else ("", f"could not name branch {name} for {head[:10]}: {err[:150]}")


def _held_open(p):
    """-> why a folder cannot go now ("" when it can): on Windows a folder something holds open cannot be renamed."""
    if sys.platform != "win32":
        return ""
    probe = p.with_name(p.name + ".fk-in-use")
    try:
        os.rename(p, probe)
        os.rename(probe, p)
    except OSError as e:
        return f"something is using it ({e.strerror}); close it and run this again"
    return ""


def _unlink_links(p, facts, run):
    """Windows: git can follow a junction and empty the folder it points to, so each folder link goes first, alone.
    -> why one could not be removed, or ""."""
    rc, tracked = _git(p, "ls-files", "-s", run=run)
    committed = {os.path.normcase(str(p / line.split("\t", 1)[1])) for line in tracked.splitlines()
                 if line.startswith("120000")}
    if sys.platform == "win32":                       # git can follow a junction and empty the folder it points to
        for link in facts["links"]:
            if os.path.normcase(link) not in committed:
                try:
                    os.rmdir(link)                    # removes the link only, never what it points to
                except OSError as e:
                    return f"the folder link {link} could not be removed ({e.strerror})"
    return ""


def delete(facts, run=fkproc.run, force=False, kept_at=None):
    """The direct delete of what assess() approved (`kept_at`: where its work was kept)
    -> (True, the line to show) or (False, why; nothing or part left)."""
    p = Path(facts["path"])
    held = _held_open(p)
    if held:
        return False, held
    from ..lifecycle.worktrees import _keep_captures, _keep_job_reports
    _keep_captures(p)
    if facts.get("main"):
        _keep_job_reports(p, facts["main"])
    bad = _unlink_links(p, facts, run)
    if bad:
        return False, bad
    saved, err = save_orphan(facts, run=run)
    if err:
        return False, err
    rc, why = _git(facts["main"], "worktree", "remove", *(["--force"] if force else []), str(p), run=run, timeout=3600)  # waiter: this pass gives up; the folder stays
    if rc != 0:
        return False, f"git worktree remove refused: {why[:200]}"
    _git(facts["main"], "worktree", "prune", run=run)
    Path(str(p) + ".json").unlink(missing_ok=True)    # the job record lifecycle/worktrees.py keeps beside it
    return True, told(facts, kept_at) + (f" Its commit is on no branch of GitHub: kept as local branch {saved}." if saved else "")


def shell_pid():
    """The process that draws the desktop (Windows Explorer), or None."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetShellWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetShellWindow(), ctypes.byref(pid))
    return pid.value or None


def lock_path():
    return Path.home() / ".fieldkit" / "recycle.lock"


def _try_lock(f):
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def one_at_a_time(what, say=None, wait=WAIT_S, shell=shell_pid):
    """One removal on this computer at a time (the system drops the lock when its process ends, so it is never
    stale), and a plain note when Explorer restarted while it ran."""
    say = say or (lambda s: print(s, file=sys.stderr, flush=True))
    lock_path().parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path(), "a+b") as f:
        end, said = time.monotonic() + wait, False
        while not _try_lock(f):
            if time.monotonic() >= end:
                raise TimeoutError(f"another removal still runs after {int(wait)} s; nothing was touched. "
                                   "Run the same command again later")
            if not said:
                say("waiting: another job is removing files on this computer (one at a time)")
                said = True
            time.sleep(0.5)
        before = shell()
        try:
            yield
        finally:
            if before and shell() != before:
                say(f"Windows Explorer restarted while Fieldkit was removing {what}; nothing was lost.")


REPORT_DIRS = ("state/reports", "state/coordination")


def unsaved_reports(path, run=fkproc.run):
    """-> the report files (state/reports, state/coordination: git-ignored) a job worktree holds that the main checkout
    does not have with the same content. A recycled worktree would take them along (job T-20261214-040701 lost its
    audit report so). [] for the main checkout, a non-worktree or any doubt about git."""
    rc, top = _git(path, "rev-parse", "--show-toplevel", run=run)
    rc2, common = _git(path, "rev-parse", "--path-format=absolute", "--git-common-dir", run=run)
    if rc or rc2:
        return []
    main = Path(common).parent
    top = Path(top)
    if main.resolve() == top.resolve():
        return []
    rc, listing = _git(top, "ls-files", "--others", "--ignored", "--exclude-standard", "--", *REPORT_DIRS, run=run)
    if rc:
        return []
    out = []
    for rel in filter(None, listing.splitlines()):
        a, b = top / rel, main / rel
        try:
            if not b.is_file() or b.read_bytes() != a.read_bytes():
                out.append(rel)
        except OSError:
            out.append(rel)
    return out


def recycle(argv, run=fkproc.run, out=print):
    """`size recycle ...`: delete the safe worktrees named. -> (argv left for gorilla-size or None, exit code)."""
    held = []
    args_ = iter(argv[1:])
    for a in args_:
        if a.startswith("-"):
            if a in VALUED:
                next(args_, "")
            continue
        for rel in unsaved_reports(a, run=run)[:20]:
            held.append((a, rel))
    if held:
        for a, rel in held:
            print(f"{a}: NOT recycled: it holds the report {rel}, which the main checkout does not have. "
                  f"Copy it first (cp -r {a}/state/reports/. <main checkout>/state/reports/), then run this again.",
                  file=sys.stderr)
        return None, 3
    if "--whole-folder" not in argv or {"--plan", "--help", "-h"} & set(argv):
        return argv, 0
    as_json = "--json" in argv
    say = (lambda s: print(s, file=sys.stderr, flush=True)) if as_json else out
    rest, done, failed, paths, args = ["recycle"], [], [], 0, iter(argv[1:])
    for a in args:
        if a.startswith("-"):
            rest.append(a)
            if a in VALUED:
                rest.append(next(args, ""))
            continue
        facts, why = assess(a, run=run)
        if facts is None:
            if why:
                say(f"{a}: not deleted directly because {why}. It goes to the Recycle Bin instead "
                    "(that frees no space until the bin is emptied).")
            rest.append(a)
            paths += 1
            continue
        with one_at_a_time(facts["path"]):
            ok, line = delete(facts, run=run)
        if ok:
            done.append({k: facts[k] for k in ("path", "bytes", "ref")})
            say(line)
        else:
            failed.append(a)
            print(f"{a}: not removed: {line}", file=sys.stderr)
    if paths:
        return rest, 3 if failed else 0
    if not done and not failed:
        return argv, 0                                  # no path at all: the program says what is wrong
    if as_json:
        out(json.dumps({"ok": not failed, "deleted_worktrees": done, "failed": failed}))
    return None, 3 if failed else 0


#: gorilla-size refuses BEFORE acting when Windows would delete instead of recycle (too big, bin full, bin off)
NO_ROOM = re.compile(r"Recycle Bin of ([A-Za-z]):|([A-Za-z]):\\ is set to delete immediately")


def no_room_advice(text):
    """-> the plain next step after that refusal, or None."""
    m = NO_ROOM.search(text)
    if not m:
        return None
    drive = (m.group(1) or m.group(2)).upper()
    return ("Nothing was deleted: it does not fit in the Recycle Bin, and Windows would have destroyed it. Either "
            f"empty the bin (this destroys what is in it): powershell -Command Clear-RecycleBin -DriveLetter {drive}\n"
            "or give the bin more room: explorer.exe shell:RecycleBinFolder, then Recycle Bin properties, "
            "custom size. Then run the same command again.")
