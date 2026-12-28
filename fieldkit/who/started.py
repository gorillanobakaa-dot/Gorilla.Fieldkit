"""Who started this program, when and why: the live parent chain up to the agent session, the model server's API
call that made it load a model, the autostart entries that name it, and the history after the parent is gone.

Pure functions take a process TABLE (rows {pid, ppid, name, cmd, create, env}) so they are tested without a live
machine; `live_table()` builds it from psutil. Read-only.
"""
from __future__ import annotations

import datetime as dt
import functools
import glob
import json
import re
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml


HERE = Path(__file__).resolve().parent
MAX_LINKS = 24


def config(path=None) -> dict:
    return load_yaml(Path(path or HERE / "who.yaml").read_text(encoding="utf-8")) or {}


def _env(pid):
    import psutil
    try:
        return psutil.Process(int(pid)).environ()
    except Exception:  # noqa: BLE001 - another user's process or gone: no environment, not an error
        return {}


def live_table(with_env=False) -> list[dict]:
    from ..core import contain
    rows = []
    for i in contain.process_table(["pid", "ppid", "name", "exe", "cmdline", "create_time", "memory_info"]):
        mem = i.get("memory_info")
        rows.append({"pid": i["pid"], "ppid": i.get("ppid") or 0, "name": i.get("name") or "?", "exe": i.get("exe") or "",
                     "cmd": " ".join(i.get("cmdline") or [])[:400], "create": i.get("create_time") or 0,
                     "bytes": getattr(mem, "private", 0) or getattr(mem, "rss", 0) if mem else 0,
                     "env": None if not with_env else _env(i["pid"])})
    return rows


def matches(target, table) -> list[dict]:
    """Rows for TARGET: a pid, or a program name with or without .exe (case-insensitive)."""
    t = str(target).strip().lower()
    if t.isdigit():
        return [r for r in table if int(r["pid"]) == int(t)]
    t = t.removesuffix(".exe")
    return [r for r in table if (r["name"] or "").lower().removesuffix(".exe") == t]


def chain(row, table) -> list[dict]:
    """ROW and its parents, nearest first. A parent started after its child is a reused pid: the chain stops there."""
    by = {int(r["pid"]): r for r in table}
    out, cur, seen = [], row, set()
    while cur is not None and int(cur["pid"]) not in seen and len(out) < MAX_LINKS:
        seen.add(int(cur["pid"]))
        out.append(cur)
        par = by.get(int(cur.get("ppid") or 0))
        if par is not None and par.get("create") and cur.get("create") and par["create"] > cur["create"] + 1:
            break
        cur = par
    return out


@functools.lru_cache(maxsize=1)
def session_titles() -> dict:
    """{session id or CLI id: title} from the desktop app's records: a title says more than an id."""
    from fieldkit.lifecycle import desktop
    out = {}
    for s in desktop.sessions():
        for key in (s["id"], s["cli"]):
            if key and s["title"]:
                out[key] = s["title"]
    return out


def session_of(row, cfg, env_of=_env) -> dict | None:
    """The agent session a process runs in, from the variables its agent sets (who.yaml agents)."""
    env = row.get("env")
    if env is None:
        env = env_of(row["pid"])
    for a in cfg.get("agents") or []:
        sid = next((env[k] for k in a.get("id") or [] if env.get(k)), None)
        if sid:
            title = next((env[k] for k in a.get("title") or [] if env.get(k)), "") or session_titles().get(sid, "")
            return {"agent": a["agent"], "id": sid, "title": title, "pid": row["pid"]}
    return None


def server_of(row, cfg) -> dict | None:
    name, cmd = (row.get("name") or "").lower(), row.get("cmd") or ""
    for s in cfg.get("servers") or []:
        if name in [n.lower() for n in s.get("names") or []] or (s.get("match_cmd") and re.search(s["match_cmd"], cmd)):
            return s
    return None


LINE_TIME = re.compile(r"^\[(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d)")


def find_request(lines, when: float, server: dict, before=600, after=10) -> dict | None:
    """The last API call in a server LOG before WHEN (epoch seconds, local time): {time, method, path, model, client}."""
    req_re = re.compile(server.get("request") or r"(?!)")
    model_re = re.compile(server.get("model") or r"(?!)", re.M)
    best, last_t, pending = None, None, None
    for line in lines:
        m = LINE_TIME.match(line)
        if m:
            last_t = dt.datetime.fromisoformat(m.group(1).replace(" ", "T")).timestamp()
        if pending is not None and pending["model"] is None:
            mm = model_re.search(line)
            if mm:
                pending["model"] = mm.group("model")
        r = req_re.search(line)
        if r and last_t is not None and when - before <= last_t <= when + after:
            g = r.groupdict()
            pending = {"time": dt.datetime.fromtimestamp(last_t).strftime("%H:%M:%S"), "method": g.get("method"),
                       "path": g.get("path"), "client": g.get("client"), "model": None}
            mm = model_re.search(line)
            if mm:
                pending["model"] = mm.group("model")
            if (g.get("path") or "").rstrip("/").endswith(("models", "health")):
                pending = None          # a listing does not load a model
                continue
            best = pending
    return best


def server_logs(server, home=None) -> list[Path]:
    pat = server.get("log") or ""
    if not pat:
        return []
    full = pat if Path(pat).is_absolute() else str(Path(home or Path.home()) / pat)
    return sorted((Path(p) for p in glob.glob(full)), key=lambda p: p.stat().st_mtime)[-2:]


def read_tail(path, limit=4_000_000) -> list[str]:
    with open(path, "rb") as f:
        f.seek(max(0, Path(path).stat().st_size - limit))
        return f.read().decode("utf-8", "replace").splitlines()


def clients(port, table) -> list[dict]:
    """Live processes connected to localhost:PORT (the server's clients now)."""
    import psutil
    try:
        conns = psutil.net_connections(kind="tcp")
    except (psutil.AccessDenied, OSError):
        return []
    pids = {c.pid for c in conns if c.raddr and c.raddr.port == int(port) and c.pid}
    by = {int(r["pid"]): r for r in table}
    return [by[p] for p in sorted(pids) if p in by]


def label(row) -> str:
    gb = (row.get("bytes") or 0) / 1e9
    size = f", {gb:.1f} GB" if gb >= 0.5 else ""
    when = dt.datetime.fromtimestamp(row["create"]).strftime("%H:%M:%S") if row.get("create") else "?"
    return f"{row['name']}({row['pid']}{size}, {when})"


def explain(row, table, cfg, env_of=_env, logs=server_logs, clients_of=clients) -> dict:
    """The answer for one process: chain, session, server call, clients, one line."""
    links = chain(row, table)
    parts, sess, call, client_chains = [label(links[0])], None, None, []
    # below a model server a process carries the server's environment, not its client's: the API call is the cause
    srv_idx = next((i for i, x in enumerate(links) if i and server_of(x, cfg)), None)
    for i, link in enumerate(links):
        if i:
            parts.append(label(link))
        srv = server_of(link, cfg) if i else None
        if srv:
            for log in reversed(logs(srv)):
                call = find_request(read_tail(log), links[i - 1].get("create") or 0, srv)
                if call:
                    call["log"] = str(log)
                    break
            parts[-1] += (f" [API call {call['method']} {call['path']}" + (f" model {call['model']}" if call.get("model")
                          else "") + f" at {call['time']}]") if call else " [no API request in its log before the load: started from the server's own window or its command line]"
            for c in clients_of(srv.get("port") or 0, table):
                if int(c["pid"]) == int(link["pid"]):
                    continue
                cs = session_of(c, cfg, env_of)
                client_chains.append({"client": label(c), "session": cs,
                                      "chain": [label(x) for x in chain(c, table)][:8]})
            break                       # above the server is the server's own parent, not the cause
        s = session_of(link, cfg, env_of) if srv_idx is None else None
        if s:
            sess = s
            parts[-1] += f" session \"{s['title'] or s['id']}\" ({s['agent']} {s['id']})"
            break
    line = " <- ".join(parts)
    for c in client_chains:
        who = c["session"]
        line += f" <- client now {c['client']}" + (f" in session \"{who['title'] or who['id']}\"" if who else "")
    return {"pid": row["pid"], "cmd": (row.get("cmd") or "")[:220], "line": line, "chain": [label(x) for x in links], "session": sess, "api_call": call,
            "clients": client_chains}


# ---------- autostart and history ----------

def autostart(name) -> list[str]:
    """Autostart entries that name NAME: Run keys, Startup folders, scheduled tasks (Windows); systemd, autostart
    desktop files and crontab (Linux)."""
    n = str(name).lower().removesuffix(".exe")
    hits = []
    if sys.platform == "win32":                     # the one list of what starts with the computer (who/startup.py)
        from . import startup
        found = startup.run_keys() + startup.startup_folders() + startup.tasks(startup.task_text(), only_start=False)
        hits = [f"{e['kind']}: {e['name']} = {e['runs']}" for e in found
                if n in f"{e['name']} {e['runs']}".lower()]
    else:
        dirs = [Path.home() / ".config/autostart", Path.home() / ".config/systemd/user", Path("/etc/systemd/system"),
                Path("/etc/xdg/autostart")]
        for d in dirs:
            if d.is_dir():
                for p in d.glob("*"):
                    try:
                        if p.is_file() and n in p.read_text(errors="ignore").lower():
                            hits.append(f"{d}: {p.name}")
                    except OSError:
                        pass
        from fieldkit import proc as fkproc
        r = fkproc.run(["crontab", "-l"], capture_output=True, text=True, timeout=20) if _which("crontab") else None
        hits += [f"crontab: {ln}" for ln in ((r.stdout if r else "") or "").splitlines() if n in ln.lower()]
    return hits[:20]


def powershell(script, timeout):
    """Run a PowerShell SCRIPT passed as -EncodedCommand: no quote is lost between Python and PowerShell."""
    import base64
    import types
    from fieldkit import proc as fkproc
    if sys.platform != "win32":                       # PowerShell is the Windows path; Linux reads journald instead
        return types.SimpleNamespace(stdout="", stderr="", returncode=0)
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    return fkproc.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc], capture_output=True,
                      text=True, timeout=timeout)


def _which(exe):
    import shutil
    return shutil.which(exe)


def journal_path(root=None) -> Path:
    from fieldkit.core import settings
    return Path(root or settings.state_root()) / "state" / "who" / "starts.jsonl"


def journal_hits(name, path=None) -> list[dict]:
    p = Path(path) if path else journal_path()
    n = str(name).lower().removesuffix(".exe")
    out = []
    for f in (p.with_suffix(".jsonl.1"), p):
        if f.is_file():
            for ln in f.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    j = json.loads(ln)
                except ValueError:
                    continue
                if n in (j.get("name") or "").lower() or str(j.get("pid")) == n:
                    out.append(j)
    return out[-10:]


SYSMON = r"""
$ErrorActionPreference='SilentlyContinue'
Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Sysmon/Operational';Id=1} -MaxEvents 5000 | ?{ $_.Message -like '*%NAME%*' } |
 Select-Object -First 10 | %{ $x=[xml]$_.ToXml(); $d=@{}; foreach($n in $x.Event.EventData.Data){$d[$n.Name]=[string]$n.'#text'}
 [pscustomobject]@{t=$_.TimeCreated.ToString('s');image=$d.Image;cmd=$d.CommandLine;parent=$d.ParentImage;parent_cmd=$d.ParentCommandLine} } | ConvertTo-Json -Compress
"""


# Security 4688 for one full program path, filtered by the event log service itself (XPath on NewProcessName, newest
# first): 0.2 s, where reading one hour of 4688 and filtering in PowerShell took over 100 s on a busy harness.
# Property index: 4 NewProcessId, 8 CommandLine, 13 ParentProcessName.
A4688 = r"""
$ErrorActionPreference='SilentlyContinue'
$x="*[System[EventID=4688] and EventData[Data[@Name='NewProcessName']='%PATH%']]"
Get-WinEvent -LogName Security -FilterXPath $x -MaxEvents 10 |
 %{ [pscustomobject]@{t=$_.TimeCreated.ToString('s');pid=[int64]$_.Properties[4].Value;creator=[string]$_.Properties[13].Value;cmd=[string]$_.Properties[8].Value} } |
 ConvertTo-Json -Compress
"""


def history(name, paths=()) -> dict:
    """Records of past starts: Fieldkit's journal, then Sysmon event 1 and Security 4688 (Windows) or journald (Linux)."""
    out = {"journal": journal_hits(name), "sysmon": [], "audit4688": [], "journald": [], "missing": []}
    from fieldkit import proc as fkproc
    if sys.platform == "win32":
        exe = str(name) if str(name).lower().endswith(".exe") or str(name).isdigit() else f"{name}.exe"
        r = powershell(SYSMON.replace("%NAME%", exe.replace("'", "")), 120)
        try:
            j = json.loads(r.stdout) if r.stdout.strip() else []
            out["sysmon"] = j if isinstance(j, list) else [j]
        except ValueError:
            pass
        if not out["sysmon"]:
            out["missing"].append("Sysmon is not installed or logged nothing (an owner step: fieldkit inbox)")
        given = [str(name)] if ("\\" in str(name) or "/" in str(name)) else []
        known = list(dict.fromkeys(list(paths) + given + [j["exe"] for j in out["journal"] if j.get("exe")]))
        for path in known[:3]:
            r = powershell(A4688.replace("%PATH%", path.replace("'", "").replace('"', "")), 60)
            try:
                j = json.loads(r.stdout) if r.stdout.strip() else []
                out["audit4688"] += j if isinstance(j, list) else [j]
            except ValueError:
                pass
        if not known:
            out["missing"].append("4688 is searched by the program's full path: give the path instead of the name, "
                                  "or let the recorder learn it (fieldkit who record)")
        elif not out["audit4688"]:
            out["missing"].append("no Security 4688 record (auditing off or unreadable: fieldkit power audit)")
    else:
        if _which("journalctl"):
            r = fkproc.run(["journalctl", "--no-pager", "-q", "--since", "-7d", "-g", str(name), "-n", "20"],
                           capture_output=True, text=True, timeout=60)
            out["journald"] = (r.stdout or "").splitlines()[-20:]
        if _which("ausearch"):
            r = fkproc.run(["ausearch", "-c", str(name)[:15], "-i", "--start", "week-ago"], capture_output=True,
                           text=True, timeout=60)
            out["journald"] += [ln for ln in (r.stdout or "").splitlines() if "type=EXECVE" in ln or "proctitle" in ln][-10:]
        else:
            out["missing"].append("auditd is not installed: no exec history before Fieldkit's recorder")
    if not out["journal"]:
        out["missing"].append("Fieldkit's start journal has no record: run fieldkit who record (event-driven)")
    return out


def stretch(target, start, end, lines=None, platform=None) -> dict:
    """Who started TARGET (a program name) between START and END, and with which command lines: the records
    `who storm` counts, read for this one program."""
    from . import storm
    name = storm.base(target).removesuffix(".exe")
    events = filter(None, map(storm.parse, storm.records(start, end, platform) if lines is None else lines))
    out = storm.summarize(ev for ev in events if ev["name"].removesuffix(".exe") == name)
    return dict(out, target=str(target), start=start, end=end)


def answer_many(targets, cfg=None, table=None, each=5) -> dict:
    """Several names at once: the running ones, from one reading of the process table. No autostart or history
    search here (seconds per name): ask one name for those."""
    cfg = cfg or config()
    table = table if table is not None else live_table()
    out = []
    for t in targets:
        rows = matches(t, table)
        out.append({"target": str(t), "live": [explain(r, table, cfg) for r in rows[:each]], "running": len(rows)})
    return {"targets": out}


def shortcut_script(name) -> str:
    """PowerShell that prints `path|target|arguments` of every shortcut called NAME in the Start Menu and Desktop folders."""
    n = str(name).replace("'", "''")
    return ("$s=New-Object -ComObject WScript.Shell;"
            "$d=@([Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('CommonPrograms'),"
            "[Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('CommonDesktopDirectory'));"
            f"foreach($x in $d){{if($x -and (Test-Path $x)){{Get-ChildItem $x -Recurse -Filter '*{n}*.lnk' -EA 0|"
            "%{$l=$s.CreateShortcut($_.FullName);\"$($_.FullName)|$($l.TargetPath)|$($l.Arguments)\"}}}")


def shortcut_lenders(name, lines) -> list[dict]:
    """Shortcuts whose NAME Task Manager shows for a program the shortcut does not carry: the shortcut's target is a
    Windows console host (conhost.exe) and the program is only its argument, so every console helper shows the name."""
    out = []
    for ln in lines:
        parts = (ln.split("|", 2) + ["", ""])[:3]
        shortcut, target, args = (x.strip() for x in parts)
        if target.lower().replace("/", "\\").rsplit("\\", 1)[-1] == "conhost.exe":
            out.append({"shortcut": shortcut, "target": target, "arguments": args,
                        "line": f"the shortcut {shortcut} starts {target} {args}: Windows shows its name for every console helper"})
    return out


def shortcuts(name) -> list[dict]:
    r = powershell(shortcut_script(name), 60)
    return shortcut_lenders(name, (r.stdout or "").splitlines())


def _is_name(target) -> bool:
    return sys.platform == "win32" and not str(target).isdigit()


def _is_name(target) -> bool:
    return sys.platform == "win32" and not str(target).isdigit()


def _starts_of(target) -> dict:
    named = not str(target).isdigit()
    return {"autostart": autostart(target) if named else [], "lent_by": shortcuts(target) if _is_name(target) else []}


def answer(target, cfg=None, table=None, with_history=True) -> dict:
    cfg = cfg or config()
    table = table if table is not None else live_table()
    rows = matches(target, table)
    res = {"target": str(target), "live": [explain(r, table, cfg) for r in rows[:5]], "running": len(rows)}
    res.update(_starts_of(target))
    if with_history and (not rows or not any(x["session"] or x["api_call"] for x in res["live"])):
        res["history"] = history(target, paths=[r["exe"] for r in rows if r.get("exe")])
    return res
