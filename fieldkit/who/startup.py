"""who startup: everything that starts with this computer, what is new since the list a person last accepted, and
Fieldkit's own entries checked against Fieldkit's own rule (a job for once a day or less never starts at a logon).

    fieldkit who startup            the answer line, Fieldkit's wrong entries, what is new, changed or gone
    fieldkit who startup --all      every entry
    fieldkit who startup --seen     remember the list as it is now

The first look remembers the list by itself (there is nothing to compare with yet). After that a look never moves
it: what is new stays marked new until a person says --seen.

Windows reads the Run keys, the Startup folders, the scheduled tasks (one `schtasks /query /xml ONE`) and the services
set to start by themselves; Sysinternals Autoruns adds the logon places those miss, only when the person accepted its
license. Linux reads the autostart files, the enabled systemd units and the @reboot lines of crontab. Read-only:
nothing is switched off here. Owner 2026-12-25: a weekly job started at every logon for days and nobody looked at
this list. What a start costs is another question: `fieldkit who storm`.
"""
from __future__ import annotations

import csv
import html
import io
import json
import os
import re
import sys
import time
from pathlib import Path

TOP = 12                                   # rows shown per group without --all
RUN_KEYS = (r"Software\Microsoft\Windows\CurrentVersion\Run", r"Software\Microsoft\Windows\CurrentVersion\RunOnce",
            r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run")
SERVICES = r"SYSTEM\CurrentControlSet\Services"
AUTO, OWN_PROCESS = 2, 0x30                # a service that starts by itself; a program of its own (not a driver)
TASK = re.compile(r"<!--\s*(\\[^\r\n]*?)\s*-->\s*(<Task\b.*?</Task>)", re.S)
TAG = "<{0}>([^<]*)</{0}>"
SPAN = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:\d+S)?)?$")
CALENDAR = (("ScheduleByMonth", 30 * 1440), ("ScheduleByWeek", 7 * 1440), ("ScheduleByDay", 1440))
MINE = re.compile(r"fieldkit", re.I)


def entry(kind, where, name, runs, when="logon", every=None) -> dict:
    runs = " ".join(str(runs or "").split())
    return {"kind": kind, "where": str(where), "name": str(name), "runs": runs, "when": when, "every": every,
            "mine": bool(MINE.search(f"{name} {runs}"))}


def key(e) -> str:
    return f"{e['kind']}|{e['where']}|{e['name']}"


# ---------- Windows ----------

def _values(hive, sub):
    """-> [(name, data)] of one registry key; nothing when it is not there."""
    import winreg
    out = []
    try:
        with winreg.OpenKey(hive, sub) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                out.append(winreg.EnumValue(k, i)[:2])
    except OSError:
        pass
    return out


def run_keys() -> list:
    import winreg
    return [entry("run key", f"{hname}\\{sub}", name, data)
            for hive, hname in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM"))
            for sub in RUN_KEYS for name, data in _values(hive, sub)]


def startup_folders(env=None) -> list:
    env = os.environ if env is None else env
    out = []
    for var in ("APPDATA", "PROGRAMDATA"):
        d = Path(env.get(var) or "") / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        if env.get(var) and d.is_dir():
            out += [entry("startup folder", d, p.name, p) for p in sorted(d.iterdir()) if p.name.lower() != "desktop.ini"]
    return out


def services() -> list:
    """Services that start by themselves and are programs of their own (drivers are left out)."""
    import winreg
    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SERVICES) as root:
            names = [winreg.EnumKey(root, i) for i in range(winreg.QueryInfoKey(root)[0])]
    except OSError:
        return out
    for name in names:
        v = dict(_values(winreg.HKEY_LOCAL_MACHINE, f"{SERVICES}\\{name}"))
        if v.get("Start") == AUTO and int(v.get("Type") or 0) & OWN_PROCESS:
            out.append(entry("service", "services", name, v.get("ImagePath"), when="boot"))
    return out


def minutes(span):
    """An ISO 8601 duration (PT5M, PT1H, P1D) -> minutes; None when it is not one."""
    m = SPAN.match(str(span or "").strip())
    if not m or not any(m.groups()):
        return None
    d, h, mi = (int(x or 0) for x in m.groups())
    return d * 1440 + h * 60 + mi


def task_every(xml):
    """-> how often a task runs by its timer, in minutes: the shortest repetition, else its calendar; None = no timer."""
    spans = [x for x in map(minutes, re.findall(TAG.format("Interval"), xml)) if x]
    if spans:
        return min(spans)
    return next((every for tag, every in CALENDAR if f"<{tag}>" in xml), None)


def tasks(text, only_start=True) -> list:
    """The scheduled tasks that a logon or a start of the computer sets off, from `schtasks /query /xml ONE`;
    `only_start=False` also gives the ones only a timer starts (`who started NAME` names every task of NAME)."""
    out = []
    for name, xml in TASK.findall(text or ""):
        when = "+".join(w for w, tag in (("logon", "<LogonTrigger"), ("boot", "<BootTrigger")) if tag in xml)
        settings = xml.partition("<Settings>")[2].partition("</Settings>")[0]
        if (only_start and not when) or "<Enabled>false</Enabled>" in settings:
            continue
        said = [html.unescape(x) for tag in ("Command", "Arguments") for x in re.findall(TAG.format(tag), xml)[:1]]
        out.append(entry("task", "scheduled tasks", name, " ".join(said), when=when or "timer", every=task_every(xml)))
    return out


def task_text(run=None) -> str:
    from fieldkit import proc as fkproc
    if run is None and sys.platform != "win32":        # Linux has no schtasks: its timers are read by linux()
        return ""
    ask = ["schtasks", "/query", "/xml", "ONE"]
    try:
        r = (run or fkproc.run)(ask, capture_output=True, text=True, timeout=120, moving=True)
    except (OSError, ValueError):
        return ""
    return r.stdout or "" if r.returncode == 0 else ""


def autoruns_rows(text) -> list:
    """Autoruns' own list (`autorunsc -a l -c`): one entry per enabled row; a location line has no entry name."""
    out = []
    for row in csv.DictReader(io.StringIO(text or "")):
        name = (row.get("Entry") or "").strip()
        if name and (row.get("Enabled") or "").strip().lower() == "enabled":
            out.append(entry("autoruns", row.get("Entry Location") or "", name,
                             row.get("Launch String") or row.get("Image Path")))
    return out


def autoruns_text(path, run=None) -> str:
    """Autoruns' logon list as text. Never with -accepteula: `path` is given only when the person accepted it."""
    from fieldkit import proc as fkproc
    try:
        r = (run or fkproc.run)([path, "-a", "l", "-c", "-nobanner"], capture_output=True, timeout=300, moving=True)
    except (OSError, ValueError):
        return ""
    raw = r.stdout or b""
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace") if r.returncode == 0 else ""


def windows(autoruns=None, run=None):
    """-> (entries, the sources read, notes). Autoruns only adds: its rows for a place already read are left out."""
    found = run_keys() + startup_folders() + tasks(task_text(run)) + services()
    sources, notes = ["Run keys", "Startup folders", "scheduled tasks", "services"], []
    if not autoruns:
        notes.append("Autoruns is not used (not here, or its license is not accepted): fieldkit who tools")
        return found, sources, notes
    rows = autoruns_rows(autoruns_text(autoruns, run))
    if not rows:
        notes.append("Autoruns gave no list: the places above are the answer")
        return found, sources, notes
    known = {(e["name"].lower(), e["runs"].lower()) for e in found}
    return found + [e for e in rows if (e["name"].lower(), e["runs"].lower()) not in known], sources + ["Autoruns"], notes


# ---------- Linux ----------

def desktop_files(dirs=None) -> list:
    dirs = dirs or (Path.home() / ".config" / "autostart", Path("/etc/xdg/autostart"))
    out = []
    for d in dirs:
        for p in sorted(Path(d).glob("*.desktop")) if Path(d).is_dir() else ():
            said = [ln[5:] for ln in p.read_text(encoding="utf-8", errors="replace").splitlines() if ln.startswith("Exec=")]
            out.append(entry("autostart file", d, p.name, said[0] if said else ""))
    return out


def unit_rows(text, where) -> list:
    """`systemctl list-unit-files --state=enabled --no-legend`: the first word of each line is a unit."""
    return [entry("systemd unit", where, ln.split()[0], ln.split()[0], when="boot" if where == "system" else "logon")
            for ln in (text or "").splitlines() if ln.split()]


def cron_rows(text) -> list:
    return [entry("crontab", "crontab", ln.split()[1] if len(ln.split()) > 1 else ln, ln.strip()[7:], when="boot")
            for ln in (text or "").splitlines() if ln.strip().startswith("@reboot")]


def _said(cmd, run=None) -> str:
    from fieldkit import proc as fkproc
    try:
        r = (run or fkproc.run)(cmd, capture_output=True, text=True, timeout=60, moving=True)
    except (OSError, ValueError):
        return ""
    return r.stdout or "" if r.returncode == 0 else ""


def linux(run=None, dirs=None):
    listing = ["systemctl", "list-unit-files", "--state=enabled", "--no-legend", "--no-pager"]
    found = (desktop_files(dirs) + unit_rows(_said(listing, run), "system")
             + unit_rows(_said([*listing[:1], "--user", *listing[1:]], run), "user") + cron_rows(_said(["crontab", "-l"], run)))
    return found, ["autostart files", "systemd units", "crontab"], []


# ---------- the list, what changed, Fieldkit's own ----------

def read(platform=None, autoruns=None, run=None):
    plat = platform or sys.platform
    if plat == "win32":
        return windows(autoruns, run)
    if plat.startswith("linux"):
        return linux(run)
    return [], [], [f"no reader for {plat}: nothing was read"]


def findings(entries, long_min=None) -> list:
    """Fieldkit's own rule on Fieldkit's own entries: a job for once a day or less often is never set off by a logon
    or a start of the computer (fieldkit/zero/schedule.py LONG_MIN). Other people's programs are listed, not judged."""
    if long_min is None:
        from fieldkit.zero.schedule import LONG_MIN as long_min
    out = []
    for e in entries:
        if e["mine"] and e["kind"] == "task" and (e["every"] or 0) >= long_min:
            out.append(f"{e['name']}: a job for once every {e['every'] // 1440} day(s) that also starts at every "
                       f"{e['when']}: see fieldkit zero schedule; a Fieldkit bug when it stays after an update")
    return out


def seen_path(root=None) -> Path:
    from fieldkit.core import settings
    return Path(root or settings.state_root()) / "state" / "who" / "startup-seen.json"


def load_seen(path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and isinstance(d.get("entries"), dict) else {}


def remember(entries, path, now=None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"t": now or time.time(), "entries": {key(e): e["runs"] for e in entries}}, indent=0),
                   encoding="utf-8")
    from ..core import heldfile
    heldfile.replace_quiet(tmp, path)      # a list somebody has open never stops the look


def compare(entries, before) -> dict:
    """-> {new, changed, gone} against the accepted list {key: what it runs}."""
    now = {key(e): e for e in entries}
    return {"new": [e for k, e in now.items() if k not in before],
            "changed": [e for k, e in now.items() if k in before and before[k] != e["runs"]],
            "gone": sorted(k for k in before if k not in now)}


def startup(platform=None, autoruns=None, run=None, path=None, seen=False, now=None, entries=None) -> dict:
    """The answer. The first look and `seen=True` remember the list as it is now; a later look alone never does."""
    found, sources, notes = (entries, ["given"], []) if entries is not None else read(platform, autoruns, run)
    path = Path(path) if path else seen_path()
    before = load_seen(path)
    kinds = {}
    for e in found:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    out = {"total": len(found), "kinds": kinds, "entries": found, "sources": sources, "notes": notes,
           "findings": findings(found), "first": not before, "since": before.get("t"),
           **compare(found, before.get("entries") or {})}
    if (seen or not before) and found:
        remember(found, path, now)
        out["remembered"] = str(path)
    return out


def line(e) -> str:
    return f"  {e['kind']:<14} {e['name'][:44]:<44} {e['runs'][:90]}"


def group(out, title, rows, top) -> None:
    if rows:
        out(title)
        for r in rows[:top]:
            out(r)
        if len(rows) > top:
            out(f"  (+{len(rows) - top} more: fieldkit who startup --all)")


def headline(r) -> str:
    said = f"{r['total']} things start with this computer"
    if r["first"]:
        return said + "; first look, so nothing is marked new yet"
    day = time.strftime("%Y-%m-%d", time.localtime(r["since"] or 0))
    return said + f"; since {day}: {len(r['new'])} new, {len(r['changed'])} changed, {len(r['gone'])} gone"


def moved(r) -> list:
    """-> [(title, rows)] of what differs from the accepted list; nothing on a first look."""
    if r["first"]:
        return []
    return [("New since the accepted list:", [line(e) for e in r["new"]]),
            ("Changed (the same name now runs something else):", [line(e) for e in r["changed"]]),
            ("Gone:", [f"  {k}" for k in r["gone"]])]


def next_step(r, differs) -> str:
    if differs and not r.get("remembered"):
        return "fieldkit who startup --seen   (after you looked: remember this list)"
    return "fieldkit who storm   (what the starts cost)"


def say(r, out=print, everything=False) -> None:
    out(headline(r) + (f"; {len(r['findings'])} Fieldkit job(s) start when they should not" if r["findings"] else ""))
    group(out, "Fieldkit's own, against its own rule:", [f"  FINDING {f}" for f in r["findings"]], len(r["findings"]))
    groups = moved(r)
    for title, rows in groups:
        group(out, title, rows, TOP)
    if everything:
        group(out, "Everything:", [line(e) for e in r["entries"]], len(r["entries"]))
    out("  by kind: " + ", ".join(f"{n} {k}" for k, n in sorted(r["kinds"].items())) + f"  (read: {', '.join(r['sources'])})")
    for n in r["notes"]:
        out(f"  NOTE: {n}")
    if r.get("remembered"):
        out("remembered: later looks mark what is new against this list")
    out("NEXT: " + next_step(r, any(rows for _, rows in groups)))
