# Version: 1.0.0 · updated 26-11-12
"""fieldkit task stop ID: stop a started task AND its worker (idea I-07, 2026-11-11).

Killing the runner's PID alone left the reparented `claude -p` worker running and editing (twice on 2026-11-11). The
runner is started in its own session, so its PID is also its process group: the stop signals that group, and every other
process whose working folder is the task's worktree (a worker that left the group), then force-kills what is still alive
after a short grace. Only processes of THIS task are touched: the group of its recorded PID and the processes working
inside its own worktree; never by name. Linux/macOS read /proc or `ps`; on Windows `fieldkit.proc.kill_tree` takes the PID's tree, and a
process that left the tree but still works in the worktree is named in `left` (never killed: it may be the caller's).
"""
import os
import signal
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

GRACE_S = 5


def _proc_rows():
    """-> [(pid, pgid, cwd)] of every process this account can read (Linux /proc); [] elsewhere."""
    rows = []
    proc = Path("/proc")
    if not proc.is_dir():
        return rows
    for d in proc.iterdir():
        if not d.name.isdigit():
            continue
        try:
            stat = (d / "stat").read_text(encoding="utf-8", errors="replace")
            pgid = int(stat.rsplit(")", 1)[1].split()[2])
            rows.append((int(d.name), pgid, os.path.realpath(os.readlink(d / "cwd"))))
        except (OSError, ValueError, IndexError):
            continue
    return rows


def targets(pid, worktree, rows=None, me=None):
    """-> sorted pids belonging to the task: its PID, its process group, and whatever works inside its worktree."""
    me = me or {os.getpid(), os.getppid()}
    wt = os.path.realpath(worktree) if worktree else ""
    out = set()
    for p, pgid, cwd in (_proc_rows() if rows is None else rows):
        if p in me:
            continue
        if (pid and (p == int(pid) or pgid == int(pid))) or (wt and (cwd == wt or cwd.startswith(wt + os.sep))):
            out.add(p)
    return sorted(out)


def _win_left(worktree, rows=None):
    """Windows: -> ([pid] of the processes still working in the worktree, note). The caller and its parents are not the
    job's. note is "" when it was looked at, else the plain words that it was not."""
    if not worktree:
        return [], ""
    from . import jobadapters
    try:
        rows = jobadapters.procs() if rows is None else rows
    except Exception as e:  # noqa: BLE001 - no process list: said, never taken as "nothing left"
        return [], f"not verified: the processes in {worktree} could not be listed ({type(e).__name__})"
    parent, mine, p = {r["pid"]: r.get("ppid") for r in rows}, set(), os.getpid()
    while p and p not in mine:
        mine.add(p)
        p = parent.get(p)
    return sorted(r["pid"] for r in rows if r["pid"] not in mine and jobadapters._inside(r.get("cwd"), worktree)), ""


def stop(t, rows=None, kill=os.kill, alive=None, sleep=time.sleep, grace=GRACE_S, kill_tree=fkproc.kill_tree):
    """Stop the task record `t`. -> {"signalled": [pids], "killed": [pids], "left": [pids]}; on Windows also "note":
    what could not be checked ("" when all was)."""
    if alive is None:
        from ..peers.peers import pid_alive as alive
    from . import jobpid
    pid, wt = t.get("pid"), t.get("worktree")
    if jobpid.reused(t):                               # the job ended long ago; this PID is another program now
        pid = None
    if sys.platform == "win32":
        if pid:
            kill_tree(pid)
        left = [int(pid)] if pid else []
        for _ in range(4):                             # proof, not hope: the PID is asked after the stop, and said if it stays
            left = [p for p in left if alive(p)]
            if not left:
                break
            sleep(0.25)
        outside, note = _win_left(wt, rows)            # a worker that left the tree is found by its working folder
        return {"signalled": [int(pid)] if pid else [], "killed": [], "left": sorted(set(left) | set(outside)),
                "note": note}
    found = targets(pid, wt, rows)
    for p in found:
        try:
            kill(p, signal.SIGTERM)
        except OSError:
            pass
    left = [p for p in found if alive(p)]
    for _ in range(int(grace * 4)):
        if not left:
            break
        sleep(0.25)
        left = [p for p in left if alive(p)]
    killed = []
    for p in left:
        try:
            kill(p, getattr(signal, "SIGKILL", signal.SIGTERM))   # Windows has no SIGKILL
            killed.append(p)
        except OSError:
            pass
    return {"signalled": found, "killed": killed, "left": [p for p in killed if alive(p)]}


def mark_dropped(tasks, tid, t, why):
    """G19.214: write `dropped: why` on the job record so the keeper never restarts it (slotfill.taken_now)."""
    if why:
        tasks._append({**(tasks.find(tid) or t), "id": tid, "dropped": why})
