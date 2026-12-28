"""The other questions: why it crashed, who locks a file, where the memory went, who talks on the network, and
which admin programs are here (with the license state). Read-only, except `crashed --arm` (starts ProcDump, local
dumps only, and only when the person accepted its license)."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from fieldkit import proc as fkproc

from .started import config, powershell


# ---------- admin programs ----------

def _dirs():
    from fieldkit.core import settings
    out = []
    sd = (settings.local_settings() or {}).get("sysinternals_dir")
    if sd:
        out.append(Path(sd))
    la = os.environ.get("LOCALAPPDATA")
    if la:
        out += [Path(la) / "PowerToys", Path(la) / "Microsoft" / "WinGet" / "Links"]
    out += [Path.home() / ".cache" / "lm-studio" / "bin", Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "PowerToys"]
    return out


def eula_accepted(key) -> bool | None:
    """True/False from the user's registry (Sysinternals keeps EulaAccepted there); None when there is no license."""
    if not key:
        return None
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, "EulaAccepted")[0] == 1
    except OSError:
        return False


def find_tool(name, cfg=None):
    """{exe, path, license} for a who.yaml tool, or None when it is not on this computer."""
    t = (cfg or config()).get("tools", {}).get(name) or {}
    for exe in t.get("exe") or []:
        for d in _dirs():
            if (d / exe).is_file():
                return {"exe": exe, "path": str(d / exe), "license": eula_accepted(t.get("eula"))}
        w = shutil.which(exe)
        if w:
            return {"exe": exe, "path": w, "license": eula_accepted(t.get("eula"))}
    return None


def usable(name, cfg=None):
    """The path of a tool that may run unattended: present and, when it has a license, accepted by the person (by
    hand, or by the mandate's license line: who/license.py)."""
    t = find_tool(name, cfg)
    return t["path"] if t and t["license"] is not False else None


def tools(cfg=None) -> dict:
    cfg = cfg or config()
    rows = []
    for name, t in cfg.get("tools", {}).items():
        if name.endswith("-linux") != (sys.platform != "win32"):
            continue
        f = find_tool(name, cfg)
        state = "missing" if not f else ("license not accepted" if f["license"] is False else "ready")
        rows.append({"tool": name, "answers": t.get("answers"), "state": state, "path": f["path"] if f else ""})
    return {"tools": rows, "next": tools_next(rows, cfg)}


def tools_next(rows, cfg, platform=None) -> list:
    """What to run for what is missing. A Sysinternals program (it has a license key) comes by the mandate's line;
    another program is named with its own install line, because no line of the mandate covers it."""
    gone = [r["tool"] for r in rows if r["state"] == "missing"]
    licensed = [t for t in gone if cfg["tools"][t].get("eula")]
    nxt = []
    if licensed and (platform or sys.platform) == "win32":
        nxt.append("fieldkit who tools install   (your one yes on the mandate allows it; it installs "
                   + ", ".join(licensed) + ")")
    if "powertoys" in gone:
        nxt.append(f"by hand, when you want it: winget install --id {(cfg.get('winget') or {}).get('powertoys')} -e")
    if any(r["state"] == "license not accepted" for r in rows):
        nxt.append("fieldkit who license   (your one yes on the mandate accepts the license for every program)")
    return nxt


# ---------- why it crashed ----------

CRASH_PS = r"""
$ErrorActionPreference='SilentlyContinue'
$s=(Get-Date).AddDays(-%DAYS%)
$f=@(%FILTERS%)
$f | %{ Get-WinEvent -FilterHashtable @{LogName=$_.l;ProviderName=$_.p;Id=$_.i;StartTime=$s} -MaxEvents 200 } |
 ?{ '%NAME%' -eq '' -or $_.Message -like '*%NAME%*' } | Sort-Object TimeCreated -Descending | Select-Object -First 30 |
 %{ [pscustomobject]@{t=$_.TimeCreated.ToString('s');source=$_.ProviderName;id=$_.Id;text=(($_.Message -split "`n") | Select-Object -First 3) -join ' | '} } |
 ConvertTo-Json -Compress
"""


def crashed(name="", days=7, cfg=None) -> dict:
    cfg = cfg or config()
    name = (name or "").replace("'", "")
    res = {"name": name, "records": [], "dumps": [], "missing": []}
    if sys.platform == "win32":
        filt = ",".join("@{l='%s';p='%s';i=%d}" % (e["log"], e["provider"], e["id"]) for e in cfg.get("crash_events") or [])
        ps = CRASH_PS.replace("%DAYS%", str(int(days))).replace("%FILTERS%", filt).replace("%NAME%", name)
        r = powershell(ps, 180)
        try:
            j = json.loads(r.stdout) if r.stdout.strip() else []
            res["records"] = j if isinstance(j, list) else [j]
        except ValueError:
            res["missing"].append("the event log could not be read: " + (r.stderr or "")[:120])
        dump_dirs = [Path(os.environ.get("LOCALAPPDATA", "")) / "CrashDumps", _dumps_dir(cfg)]
        if name and not res["records"]:
            # 2026-12-11 07:05: Explorer died with no record of its own, but four per-user services ended in the same
            # second (7031): a crash of the whole user session shows only there
            other = crashed("", days, cfg)["records"]
            if other:
                res["missing"].append(f"{len(other)} other crash record(s) in the last {days} day(s), newest "
                                      f"{other[0].get('t')} {other[0].get('source')}: fieldkit who crashed")
        if not res["records"]:
            res["missing"].append("no crash record: Windows Error Reporting is off on purpose (telemetry cut); "
                                  "arm a local dump for next time: fieldkit who crashed NAME --arm")
        if find_tool("appcrashview", cfg):
            res["missing"].append("AppCrashView is here: it reads the same records with more detail")
    else:
        dump_dirs = [_dumps_dir(cfg), Path("/var/lib/systemd/coredump")]
        if shutil.which("coredumpctl"):
            r = fkproc.run(["coredumpctl", "--no-pager", "list"] + ([name] if name else []), capture_output=True,
                           text=True, timeout=60)
            res["records"] += [{"source": "coredumpctl", "text": ln} for ln in (r.stdout or "").splitlines()[-15:]]
        if shutil.which("journalctl"):
            r = fkproc.run(["journalctl", "--no-pager", "-q", "-k", "--since", f"-{int(days)}d", "-g",
                            "segfault|Out of memory|Killed process" + (f"|{name}" if name else "")],
                           capture_output=True, text=True, timeout=60)
            res["records"] += [{"source": "kernel", "text": ln} for ln in (r.stdout or "").splitlines()[-15:]
                               if not name or name.lower() in ln.lower()]
        if not res["records"]:
            res["missing"].append("no crash record in coredumpctl or the kernel log")
    for d in dump_dirs:
        if d.is_dir():
            res["dumps"] += [str(p) for p in sorted(d.glob("*.dmp"), key=lambda p: p.stat().st_mtime)[-10:]
                             if not name or name.lower() in p.name.lower()]
    return res


def _dumps_dir(cfg):
    from fieldkit.core import settings
    return Path(settings.state_root()) / (cfg.get("dumps_dir") or "state/dumps")


def arm(name, cfg=None) -> dict:
    """Start ProcDump waiting for NAME: a full local dump on an unhandled exception. Nothing is uploaded."""
    cfg = cfg or config()
    tool = "procdump-linux" if sys.platform != "win32" else "procdump"
    t = find_tool(tool, cfg)
    if not t:
        return {"armed": False, "why": "ProcDump is not on this computer (Sysinternals); fieldkit who tools"}
    if t["license"] is False:
        return {"armed": False, "why": "ProcDump's license is not accepted yet: your one yes on the mandate "
                                       "covers it; fieldkit who license"}
    out = _dumps_dir(cfg)
    out.mkdir(parents=True, exist_ok=True)
    args = [t["path"], "-e", "-ma", "-w", name, str(out)] if sys.platform == "win32" else \
        [t["path"], "-e", "-w", name, str(out)]
    import subprocess
    kw = {"creationflags": fkproc.BACKGROUND} if sys.platform == "win32" else {"start_new_session": True}
    p = fkproc.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    return {"armed": True, "pid": p.pid, "dumps": str(out),
            "why": f"ProcDump (pid {p.pid}) waits for {name} and writes a dump to {out} when it crashes"}


# ---------- who locks this file ----------

def locks(path, cfg=None) -> dict:
    from fieldkit import observe
    res = {"path": str(path), "holders": [], "handle": [], "missing": []}
    a = observe.ask("open-file", str(path))
    if isinstance(a, list):
        res["holders"] = a
    elif isinstance(a, dict):
        res["holders"] = a.get("holders") or a.get("processes") or []
        if a.get("error"):
            res["missing"].append(a["error"])
    h = usable("handle", cfg) if sys.platform == "win32" else None
    if h:
        r = fkproc.run([h, "-nobanner", str(path)], capture_output=True, text=True, timeout=120)
        res["handle"] = [ln for ln in (r.stdout or "").splitlines() if " pid: " in ln][:30]
    elif sys.platform == "win32":
        res["missing"].append("Sysinternals Handle is missing or its license is not accepted: only the Restart "
                              "Manager answer (files) is shown; PowerToys File Locksmith is the click-only twin")
    return res


# ---------- which program answers a question, and what is said of it ----------

def process_source(question, cfg=None, platform=None, which=None) -> dict:
    """-> {source, path}: the program that answers `question` ('busy' or 'memory') on this system, said by name.
    Windows: PsList (busy) when present and its license accepted (`usable`), else Windows' own records through psutil;
    RAMMap and VMMap are windows that need a click, so `memory` always reads Windows' own records (row G19.135).
    Linux: the process table (`ps`), and `pidstat` named when it is installed; no Windows program is ever asked for."""
    import shutil
    plat = platform or sys.platform
    if plat == "win32":
        path = usable("pslist", cfg) if question == "busy" else None
        return {"source": "PsList (Sysinternals)" if path else "Windows' own records (psutil)", "path": path}
    tools = [n for n in ("ps", "pidstat") if (which or shutil.which)(n)]
    return {"source": "the process table (" + ", ".join(tools or ["/proc"]) + ")", "path": None}


def pslist_threads(path, run=None) -> dict:
    """-> {program name: threads} from `pslist -nobanner` (columns: Name Pid Pri Thd Hnd ...), {} when it cannot be read."""
    try:
        r = (run or fkproc.run)([path, "-nobanner"], capture_output=True, text=True, timeout=60, moving=True)
    except (OSError, subprocess.SubprocessError):
        return {}
    out = {}
    for ln in (r.stdout or "").splitlines():
        w = ln.split()
        if len(w) >= 4 and w[1].isdigit() and w[3].isdigit():
            out[w[0].lower()] = out.get(w[0].lower(), 0) + int(w[3])
    return out


# ---------- where the memory went ----------

def _http_json(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.load(r)
    except Exception:  # noqa: BLE001 - a server that is not running is an answer, not an error
        return None


def loaded_models(cfg=None) -> list[dict]:
    """The models LM Studio and Ollama hold in memory now: [{server, model, bytes}]."""
    models = []
    lms = usable("lms", cfg)
    if lms:
        r = fkproc.run([lms, "ps", "--json"], capture_output=True, text=True, timeout=30)
        try:
            models += [{"server": "LM Studio", "model": m.get("identifier") or m.get("modelKey"),
                        "bytes": m.get("sizeBytes") or 0} for m in json.loads(r.stdout or "[]")]
        except ValueError:
            pass
    o = _http_json("http://127.0.0.1:11434/api/ps")
    models += [{"server": "Ollama", "model": m.get("name"), "bytes": m.get("size") or 0} for m in (o or {}).get("models", [])]
    return models


def memory(top=10, cfg=None) -> dict:
    import psutil
    from .started import live_table
    vm, sw = psutil.virtual_memory(), psutil.swap_memory()
    table = live_table()
    groups = {}
    for r in table:
        g = groups.setdefault(r["name"], {"name": r["name"], "bytes": 0, "count": 0, "biggest_pid": r["pid"], "big": 0})
        g["bytes"] += r["bytes"] or 0
        g["count"] += 1
        if (r["bytes"] or 0) > g["big"]:
            g["big"], g["biggest_pid"] = r["bytes"] or 0, r["pid"]
    rows = sorted(groups.values(), key=lambda g: -g["bytes"])[:top]
    models = loaded_models(cfg)
    gb = 1e9
    line = (f"RAM {vm.percent:.0f}% used ({(vm.total - vm.available) / gb:.1f} of {vm.total / gb:.1f} GB), swap "
            f"{sw.percent:.0f}%" + (f"; biggest {rows[0]['name']} {rows[0]['bytes'] / gb:.1f} GB" if rows else "")
            + (f"; local models loaded: " + ", ".join(f"{m['model']} {m['bytes'] / gb:.1f} GB" for m in models)
               if models else ""))
    src = process_source("memory", cfg)
    from . import footprint
    return {"source": src["source"], "fieldkit": footprint.groups(table), "line": line, "percent": vm.percent, "total": vm.total, "available": vm.available, "swap_percent": sw.percent,
            "top": rows, "models": models}


# ---------- who talks on the network ----------

def talks(pid=None, top=15) -> dict:
    import psutil
    try:
        conns = psutil.net_connections(kind="inet")
    except (psutil.AccessDenied, OSError) as e:
        return {"error": str(e), "talkers": [], "listening": []}
    names = {}
    def nm(p):
        if p not in names:
            try:
                names[p] = psutil.Process(p).name()
            except Exception:  # noqa: BLE001 - gone or another user's
                names[p] = "?"
        return names[p]
    talk, listen = {}, []
    for c in conns:
        if pid and c.pid != int(pid):
            continue
        if c.status == "LISTEN" and c.pid:
            listen.append({"pid": c.pid, "name": nm(c.pid), "port": c.laddr.port, "ip": c.laddr.ip})
        elif c.raddr and c.pid:
            t = talk.setdefault(c.pid, {"pid": c.pid, "name": nm(c.pid), "connections": 0, "remotes": set()})
            t["connections"] += 1
            t["remotes"].add(f"{c.raddr.ip}:{c.raddr.port}")
    rows = sorted(talk.values(), key=lambda t: -t["connections"])[:top]
    for t in rows:
        t["remotes"] = sorted(t["remotes"])[:8]
    return {"talkers": rows, "listening": sorted(listen, key=lambda x: x["port"])[:40],
            "when": dt.datetime.now().strftime("%H:%M:%S")}
