"""The start recorder: a cheap, event-driven log of program starts, kept for months (state/who/starts.jsonl).

Windows: one PowerShell process waits on WMI process-start events (Win32_ProcessStartTrace, a kernel trace, when run
as administrator; else __InstanceCreationEvent, which needs no rights). Linux: the kernel's process-event connector
(netlink, needs root). No polling loop of our own: the reader blocks until the system reports a start.
Kept: starts whose name is on the watch list (who.yaml) or that run inside an agent session. Each kept line names the
parent and the session. Every hour a heartbeat line records the recorder's own CPU seconds, so its cost is shown.
"""
from __future__ import annotations

import json
import os
import socket
import struct
import sys
import time
from pathlib import Path

from .started import config, journal_path, session_of

PS_WAIT = r"""
$ErrorActionPreference='Stop'
$admin=([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if($admin){ $q="SELECT * FROM Win32_ProcessStartTrace" } else { $q="SELECT * FROM __InstanceCreationEvent WITHIN 1 WHERE TargetInstance ISA 'Win32_Process'" }
Register-CimIndicationEvent -Query $q -SourceIdentifier fkwho | Out-Null
[Console]::Out.WriteLine((@{source=$(if($admin){'kernel-trace'}else{'wmi'})} | ConvertTo-Json -Compress)); [Console]::Out.Flush()
while($true){
  $e=Wait-Event -SourceIdentifier fkwho; Remove-Event -EventIdentifier $e.EventIdentifier
  $n=$e.SourceEventArgs.NewEvent
  if($admin){ $o=@{pid=[int]$n.ProcessID;ppid=[int]$n.ParentProcessID;name=[string]$n.ProcessName} }
  else{ $p=$n.TargetInstance; $o=@{pid=[int]$p.ProcessId;ppid=[int]$p.ParentProcessId;name=[string]$p.Name;cmd=[string]$p.CommandLine} }
  [Console]::Out.WriteLine(($o | ConvertTo-Json -Compress)); [Console]::Out.Flush()
}
"""


def keep(ev, cfg) -> bool:
    """Pure: is this start worth a line? Only names on the watch list (who.yaml), so months stay a few MB."""
    import re
    name = (ev.get("name") or "").lower()
    return any(w in name for w in cfg.get("watch") or []) or bool(
        cfg.get("watch_cmd") and re.search(cfg["watch_cmd"], ev.get("cmd") or "", re.I))


def enrich(ev, cfg):
    """Parent name, command line and session for a start event (live, read at once while the parent still runs)."""
    import psutil
    out = dict(ev, t=time.strftime("%Y-%m-%dT%H:%M:%S"))
    try:
        p = psutil.Process(int(ev["pid"]))
        out.setdefault("cmd", " ".join(p.cmdline())[:400])
        out["exe"] = p.exe()
    except Exception:  # noqa: BLE001 - already gone: keep what the event said
        pass
    try:
        par = psutil.Process(int(ev.get("ppid") or 0))
        out["parent"] = par.name()
        out["parent_cmd"] = " ".join(par.cmdline())[:200]
    except Exception:  # noqa: BLE001
        out["parent"] = None
    s = session_of({"pid": ev["pid"], "env": None}, cfg) or (session_of({"pid": ev.get("ppid") or 0, "env": None}, cfg)
                                                            if ev.get("ppid") else None)
    if s:
        out["session"] = {"agent": s["agent"], "id": s["id"], "title": s["title"]}
    return out


def write(line: dict, path: Path, max_bytes: int):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.stat().st_size > max_bytes:
        os.replace(path, path.with_suffix(".jsonl.1"))
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def _events_windows():
    from fieldkit import proc as fkproc
    import subprocess
    p = fkproc.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_WAIT], stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, bufsize=1)
    yield {"child": p.pid}
    for ln in p.stdout:
        try:
            yield json.loads(ln)
        except ValueError:
            continue


NETLINK_CONNECTOR, CN_IDX_PROC, PROC_EVENT_EXEC = 11, 1, 0x00000002


def _events_linux():
    """Exec events from the kernel's process-event connector (root only)."""
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM, NETLINK_CONNECTOR)
    s.bind((os.getpid(), CN_IDX_PROC))
    # nlmsghdr(16) + cn_msg(20) + op(4): PROC_CN_MCAST_LISTEN = 1
    msg = struct.pack("=IHHII", 16 + 20 + 4, 3, 0, 0, os.getpid()) + struct.pack("=IIIIHH", CN_IDX_PROC, 1, 0, 0, 4, 0) \
        + struct.pack("=I", 1)
    s.send(msg)
    yield {"source": "proc-connector"}
    while True:
        data = s.recv(4096)
        what = struct.unpack_from("=I", data, 36)[0]
        if what != PROC_EVENT_EXEC:
            continue
        pid = struct.unpack_from("=I", data, 52)[0]
        try:
            name = Path(f"/proc/{pid}/comm").read_text().strip()
            ppid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")[:400]
        except (OSError, ValueError, IndexError):
            continue
        yield {"pid": pid, "ppid": ppid, "name": name, "cmd": cmd}


def run(path=None, seconds=None, log=print) -> int:
    """Record until stopped (or for SECONDS). Exit 3 when this system cannot give start events without rights."""
    import psutil
    cfg = config()
    path = Path(path) if path else journal_path()
    if sys.platform == "win32":
        events = _events_windows()
    else:
        if os.geteuid() != 0:
            log("NEEDS-ADMIN: Linux gives start events only to root (the process-event connector). History comes "
                "from journald and auditd meanwhile.\nNEXT: sudo fieldkit who record")
            return 3
        events = _events_linux()
    me, child = psutil.Process(), None
    t0 = last_beat = time.time()
    kept = seen = 0
    write({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "recorder": "start", "pid": os.getpid()}, path,
          cfg.get("journal_max_bytes", 5_000_000))
    log(f"recording program starts to {path} (stop it by its pid {os.getpid()})")
    for ev in events:
        if "child" in ev:
            child = psutil.Process(ev["child"])
            continue
        if "source" in ev:
            log(f"source: {ev['source']}")
            continue
        seen += 1
        if "cmd" not in ev:                 # the kernel trace names the program only
            try:
                ev["cmd"] = " ".join(psutil.Process(int(ev["pid"])).cmdline())[:400]
            except Exception:  # noqa: BLE001 - already gone
                ev["cmd"] = ""
        if keep(ev, cfg):
            write(enrich(ev, cfg), path, cfg.get("journal_max_bytes", 5_000_000))
            kept += 1
        now = time.time()
        if now - last_beat >= 3600 or (seconds and now - t0 >= seconds):
            cpu = sum(sum(p.cpu_times()[:2]) for p in (me, child) if p is not None and p.is_running())
            write({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "recorder": "heartbeat", "starts_seen": seen,
                   "kept": kept, "cpu_seconds": round(cpu, 2), "hours": round((now - t0) / 3600, 2)}, path,
                  cfg.get("journal_max_bytes", 5_000_000))
            last_beat = now
            if seconds and now - t0 >= seconds:
                break
    if child is not None and child.is_running():
        child.kill()        # the PowerShell reader this run started
    return 0


def cost(path=None) -> dict:
    """The recorder's measured cost: CPU seconds per hour from its heartbeats."""
    path = Path(path) if path else journal_path()
    beats = []
    if path.is_file():
        for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if '"heartbeat"' in ln:
                try:
                    beats.append(json.loads(ln))
                except ValueError:
                    pass
    if not beats:
        return {"heartbeats": 0, "cpu_seconds_per_hour": None}
    b = beats[-1]
    return {"heartbeats": len(beats), "cpu_seconds_per_hour": round(b["cpu_seconds"] / max(b["hours"], 1e-6), 2),
            "starts_seen": b["starts_seen"], "kept": b["kept"]}
