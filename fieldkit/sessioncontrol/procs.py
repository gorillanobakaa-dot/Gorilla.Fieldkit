"""Processes for session control: a table, the proven tree of one session, stop, pause, resume. Standard library only.

A process is touched only when its command line holds the session id (the PROOF) or it is a descendant of such a
process. Nothing is found by name alone, never by age or silence."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time

NT = sys.platform == "win32"


def _run(cmd, **kw):
    """Hidden-window run: Fieldkit's own when installed, else the same flags by hand (the Toolbox copy has no Fieldkit)."""
    try:
        from fieldkit import proc as fkproc
        return fkproc.run(cmd, **kw)
    except ImportError:
        if sys.platform == "win32":
            kw.setdefault("creationflags", 0x08000000)
        return getattr(subprocess, "run")(cmd, **kw)


def table():
    """-> [{pid, ppid, name, cmd}] of every process, on Windows with `born`; [] when the system gives none."""
    rows = []
    try:
        if sys.platform == "win32":
            ps = ("Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine,"
                  "@{n='Born';e={$_.CreationDate.ToFileTimeUtc()}} | "
                  "ConvertTo-Json -Compress")
            out = _run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                                 timeout=60, encoding="utf-8", errors="replace").stdout
            data = json.loads(out) if out.strip() else []
            for r in data if isinstance(data, list) else [data]:
                rows.append({"pid": int(r["ProcessId"]), "ppid": int(r["ParentProcessId"] or 0),
                             "name": r.get("Name") or "", "cmd": r.get("CommandLine") or "", "born": r.get("Born")})
        else:
            out = _run(["ps", "-eo", "pid=,ppid=,comm=,args="], capture_output=True, text=True,
                                 timeout=30).stdout
            for line in out.splitlines():
                p = line.split(None, 3)
                if len(p) >= 3 and p[0].isdigit() and p[1].isdigit():
                    rows.append({"pid": int(p[0]), "ppid": int(p[1]), "name": os.path.basename(p[2]),
                                 "cmd": p[3] if len(p) > 3 else p[2]})
    except (OSError, ValueError, subprocess.SubprocessError, KeyError):
        return []
    return rows


def descendants(rows, root):
    """root and every process below it, by parent links. One older than the parent it names is not its child: Windows
    gives the number of a parent that ended to a new program (Linux and macOS hand the child to another parent)."""
    kids, born = {}, {r["pid"]: r.get("born") for r in rows}
    for r in rows:
        mine, parent = r.get("born"), born.get(r["ppid"])
        if mine is not None and parent is not None and mine < parent:
            continue
        kids.setdefault(r["ppid"], []).append(r["pid"])
    seen, todo = [], [root]
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.append(pid)
        todo.extend(kids.get(pid, []))
    return seen


def proven_roots(rows, sid, name_patterns, me=None):
    """Processes of this agent whose command line holds the FULL session id. Never this process or its parents."""
    import re
    if not sid or len(sid) < 8:
        return []
    mine = set()
    pid = me or os.getpid()
    by = {r["pid"]: r for r in rows}
    while pid in by and pid not in mine:
        mine.add(pid)
        pid = by[pid]["ppid"]
    out = [r for r in rows if sid in r["cmd"] and r["pid"] not in mine
           and any(re.search(p, r["name"], re.I) for p in name_patterns)]
    roots = {r["pid"] for r in out}
    return [r for r in out if r["ppid"] not in roots]        # the top of each tree only


def tree_of(rows, sid, name_patterns, me=None):
    """-> the pids that may be touched for this session: proven roots and their descendants; [] when no proof."""
    pids = []
    for root in proven_roots(rows, sid, name_patterns, me):
        pids.extend(p for p in descendants(rows, root["pid"]) if p not in pids)
    return pids


def alive(pid):
    try:
        if sys.platform == "win32":
            return any(r["pid"] == pid for r in table())
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _nt_each(pids, fn):
    import ctypes
    k, n = ctypes.windll.kernel32, ctypes.windll.ntdll
    done = []
    for pid in pids:
        h = k.OpenProcess(0x0800, False, pid)               # PROCESS_SUSPEND_RESUME
        if h:
            try:
                if getattr(n, fn)(h) == 0:
                    done.append(pid)
            finally:
                k.CloseHandle(h)
    return done


def pause(pids):
    """Suspend each pid. -> the pids suspended."""
    if sys.platform == "win32":
        return _nt_each(pids, "NtSuspendProcess")
    return _sig(pids, signal.SIGSTOP)


def resume(pids):
    if sys.platform == "win32":
        return _nt_each(pids, "NtResumeProcess")
    return _sig(pids, signal.SIGCONT)


def _sig(pids, sig):
    done = []
    for pid in pids:
        try:
            os.kill(pid, sig)
            done.append(pid)
        except OSError:
            pass
    return done


def stop(pids, grace=10, sleep=time.sleep):
    """Polite stop first, then after `grace` seconds a forced kill of what is left. -> {stopped, left}."""
    soft = signal.SIGTERM
    try:
        if sys.platform == "win32":
            _run(["taskkill"] + [a for p in pids for a in ("/PID", str(p))], capture_output=True, timeout=30)
        else:
            for pid in pids:
                os.kill(pid, soft)
    except (OSError, subprocess.SubprocessError):
        pass
    end = time.time() + grace
    while time.time() < end and any(alive(p) for p in pids):
        sleep(0.5)
    rest = [p for p in pids if alive(p)]
    try:
        if sys.platform == "win32":
            if rest:
                _run(["taskkill", "/F"] + [a for p in rest for a in ("/PID", str(p))], capture_output=True, timeout=30)
        else:
            for pid in rest:
                os.kill(pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    left = [p for p in pids if alive(p)]
    return {"stopped": [p for p in pids if p not in left], "left": left}
