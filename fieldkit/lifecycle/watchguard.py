# Version: 1.0.0 · updated 26-12-20
"""A turn may not end while a job this session started has no watcher (plan G12.2; mistake zero.ended-turn-without-watcher).

Headless jobs never wake a desktop session; only the session's own background commands do. So at the end of a turn
every job this session started that still runs needs a live `fieldkit task watch ID` from this session; if not, the
Stop hook refuses the turn once and names the exact command. A second stop passes (stop_hook_active), so it never
blocks forever. Nothing here kills, cancels or times out anything: a watcher only waits.

Files: state/lifecycle/watchguard/starts/SESSION.txt (one job id per line, written by `task start`),
state/lifecycle/watchguard/watchers/PID.json (written by `task watch` while it runs). Plain code, no model.
"""
import json
import os
import re
from pathlib import Path

from ..core.settings import state_root as _state_root

SAFE = re.compile(r"[^A-Za-z0-9_-]")


def _dir():
    base = os.environ.get("FIELDKIT_WATCHGUARD_DIR")
    if base:
        return Path(base)
    return _state_root(Path(__file__).resolve().parents[2]) / "state" / "lifecycle" / "watchguard"


def session_id(call=None):
    sid = str((call or {}).get("session_id") or "")
    if not sid:
        sid = Path(str((call or {}).get("transcript_path") or "")).stem
    return SAFE.sub("_", sid or os.environ.get("CLAUDE_SESSION_ID", "") or "unknown")[:80]


def note_start(tid, session=None):
    """Remember that this session started job TID."""
    d = _dir() / "starts"
    d.mkdir(parents=True, exist_ok=True)
    with (d / f"{session or session_id()}.txt").open("a", encoding="utf-8") as f:
        f.write(f"{tid}\n")


def note_watch(ids, session=None, pid=None):
    """Write the marker of a running watcher; -> the marker path (the caller removes it at exit)."""
    d = _dir() / "watchers"
    d.mkdir(parents=True, exist_ok=True)
    pid = pid or os.getpid()
    p = d / f"{pid}.json"
    p.write_text(json.dumps({"pid": pid, "ids": sorted(ids), "session": session or session_id()}), encoding="utf-8")
    return p


def _alive(pid):
    from ..method.ci_wake import pid_alive
    return pid_alive(pid)


def check(session, led, alive=None):
    """-> [reason] for each job this session started that still runs and has no live watcher from this session."""
    alive = alive or _alive
    try:
        mine = (_dir() / "starts" / f"{session}.txt").read_text(encoding="utf-8").split()
    except OSError:
        return []
    covered = set()
    wd = _dir() / "watchers"
    for p in (wd.glob("*.json") if wd.is_dir() else ()):
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("session") in (session, "unknown") and alive(m.get("pid")):
            covered.update(m.get("ids") or [])
    open_ids = [t for t in dict.fromkeys(mine) if (led.get(t) or {}).get("status") == "started" and t not in covered]
    return [f"job {t} is still running and nothing watches it: a headless job never wakes this session, so its end "
            f"would go unseen (lost: hours). Start in the background: fieldkit task watch {t}" for t in open_ids]


def start_watcher(tid):
    """G15.4: `task start` starts its own background `task watch TID` (detached, no console, no model), so the end-of-turn
    check finds a live watcher with nobody typing it. -> the pid, or 0 when it could not start (the check then still
    names the command). The watcher only waits; it kills nothing."""
    import contextlib
    import subprocess
    import sys

    from .. import proc as fkproc
    try:
        kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "env": {**os.environ, "FIELDKIT_BUDGET": "off", "FIELDKIT_AUTOWATCH": "off"}}
        if os.name == "nt":
            kw["creationflags"] = fkproc.BACKGROUND
        else:
            kw["start_new_session"] = True
        pid = fkproc.Popen([sys.executable, "-m", "fieldkit", "task", "watch", tid], **kw).pid
    except Exception:  # noqa: BLE001 - no watcher is never a reason to stop a job
        return 0
    with contextlib.suppress(Exception):
        from ..core import procs
        procs.record(pid, "task-watch", f"fieldkit task watch {tid} started by task start (G15.4)")
    return pid
