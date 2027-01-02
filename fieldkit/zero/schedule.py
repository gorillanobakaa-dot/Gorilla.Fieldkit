# Version: 1.0.1 · updated 26-12-22
"""The scheduled comms check: `fieldkit net check` every 15 minutes, as the owner, on Windows, Linux and macOS.

The same pattern as `fieldkit hog install` (fieldkit/hog/install.py): a Windows task in the owner's own context
(InteractiveToken, no stored password, not SYSTEM, LeastPrivilege) run by pythonw.exe; a systemd USER timer; a
LaunchAgent. 2026-10-25 night: the cable net went quiet with both listeners down and nobody noticed until morning;
this runs the check, revives the cable through `fieldkit peers link heal --revive`, retries unacked messages, and
flags silent stations on the PLAN.md Board, with nobody awake. Undo: `fieldkit net schedule --remove`.
Without --apply it prints what it would write and run, and changes nothing.
"""
import csv
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import zlib
from pathlib import Path
from xml.sax.saxutils import escape

TASK = "Fieldkit net comms check"
UNIT = "fieldkit-net"
LABEL = "com.fieldkit.net"
ROOT = Path(__file__).resolve().parents[2]
EVERY_MIN = 15
ARGS = ["-m", "fieldkit", "net", "check", "--scheduled"]
NET = {"task": TASK, "unit": UNIT, "label": LABEL, "args": ARGS, "every": EVERY_MIN, "limit": 0,   # never stopped on time (G14.47)
       "what": "fieldkit net check: the comms check of the agent net (leases, cable revive, unacked retries)"}
# Z1: `fieldkit task watch --act --scheduled` every 5 minutes, the same three mechanisms under their own names
WATCH = {"task": "Fieldkit task watch", "unit": "fieldkit-task-watch", "label": "com.fieldkit.task-watch",
         "args": ["-m", "fieldkit", "task", "watch", "--act", "--scheduled"], "every": 5, "limit": 0,
         "what": "fieldkit task watch: a started task that ended blocked, went silent or died is found and said"}


def _pythonw(python):
    p = Path(python)
    w = p.with_name("pythonw.exe")
    return str(w) if w.is_file() else str(p)


LONG_MIN = 24 * 60        # a job that runs once a day or less often is never started by a logon, a boot or a load


def offset_s(name, every):
    """-> the seconds after the round minute at which the timer NAME starts: its own, the same on every computer.
    2026-12-25: every Fieldkit timer had the start 00:00:00, so the keeper, the resource watch, the thermal keeper and
    the comms check started in the same second every five minutes, four Python programs of 40-70 MB at once, and the
    weekly scorecard started two minutes after every logon beside them (0.6 GB, 120 CPU-seconds)."""
    return zlib.crc32(name.encode("utf-8")) % (min(int(every), 60) * 60)


def boundary(name, every):
    """-> the StartBoundary of a Windows timer: the first of January 2026 plus the timer's own offset."""
    m, s = divmod(offset_s(name, every), 60)
    return f"2026-01-01T00:{m:02d}:{s:02d}"


def _limit_xml(job):
    """A job's `limit` in minutes (default 0 = no limit, G19.277: a job that waits or queues is never stopped on time alone). LONG HORIZON (2026-12-14): the keeper pass was stopped
    by Windows at 5 minutes while it started jobs, before it saved them, so the next pass started the same rows again."""
    m = int(job.get("limit", 0))
    return f"PT{m}M" if m > 0 else "PT0S"


def _limit_systemd(job):
    m = int(job.get("limit", 0))
    return str(m * 60) if m > 0 else "infinity"


def task_xml(python, root, user=None, every=EVERY_MIN, job=NET):
    user = user or f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")
    # a weekly job waits for its own time (StartWhenAvailable runs a missed one); a frequent one also starts after a logon
    logon = "" if every >= LONG_MIN else (f"\n    <LogonTrigger><Enabled>true</Enabled><UserId>{escape(user)}</UserId>"
                                          f"<Delay>PT{120 + offset_s(job['task'], every) % 240}S</Delay></LogonTrigger>")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{escape(job["what"])}. Written by fieldkit net schedule.</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger><Enabled>true</Enabled><StartBoundary>{boundary(job["task"], every)}</StartBoundary><Repetition><Interval>PT{every}M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition></TimeTrigger>{logon}
  </Triggers>
  <Principals><Principal id="Author"><UserId>{escape(user)}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>{_limit_xml(job)}</ExecutionTimeLimit>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author"><Exec><Command>{escape(_pythonw(python))}</Command><Arguments>{escape(" ".join(job["args"]))}</Arguments><WorkingDirectory>{escape(str(root))}</WorkingDirectory></Exec></Actions>
</Task>
"""


def systemd_units(python, root, every=EVERY_MIN, job=NET):
    service = f"""[Unit]
Description={job["what"]}

[Service]
Type=oneshot
WorkingDirectory={root}
ExecStart={python} {" ".join(job["args"])}
Nice=10
TimeoutStartSec={_limit_systemd(job)}
"""
    timer = f"""[Unit]
Description=Run fieldkit net check every {every} minutes

[Timer]
{"" if every >= LONG_MIN else "OnBootSec=3min" + chr(10)}OnCalendar={"weekly" if every >= 7 * 24 * 60 else f"*:0/{every}"}
RandomizedDelaySec={min(int(every), 60) * 12}
FixedRandomDelay=true
Persistent=true
Unit={job['unit']}.service

[Install]
WantedBy=timers.target
"""
    return service, timer


def launchd_plist(python, root, every=EVERY_MIN, job=NET):
    args = "".join(f"<string>{escape(a)}</string>" for a in [python] + job["args"])
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{job['label']}</string>
  <key>ProgramArguments</key><array>{args}</array>
  <key>WorkingDirectory</key><string>{escape(str(root))}</string>
  <key>StartInterval</key><integer>{every * 60}</integer>
  <key>RunAtLoad</key><{"false" if every >= LONG_MIN else "true"}/>
  <key>Nice</key><integer>10</integer>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string>/dev/null</string>
</dict></plist>
"""


def _updated(root):
    from ..core.installed import updated_folder
    return updated_folder(root)


def plan(platform=None, python=None, root=None, home=None, state=None, job=NET):
    """-> steps ("write"|"write-utf16", path, text) / ("run", argv). Pure: the tests read it without touching the OS."""
    platform = platform or sys.platform
    python = python or sys.executable
    root = root or ROOT
    home = Path(home or Path.home())
    work = _updated(root)
    if platform == "win32":
        xml = Path(state or (Path(root) / "state" / "coordination")) / ("net-task.xml" if job is NET else f"{job['unit']}.xml")
        return [("write-utf16", xml, task_xml(python, work, every=job["every"], job=job)),
                ("run", ["schtasks", "/Create", "/TN", job["task"], "/XML", str(xml), "/F"])]
    if platform.startswith("linux"):
        d = home / ".config" / "systemd" / "user"
        svc, tmr = systemd_units(python, work, every=job["every"], job=job)
        return [("write", d / f"{job['unit']}.service", svc), ("write", d / f"{job['unit']}.timer", tmr),
                ("run", ["systemctl", "--user", "daemon-reload"]),
                ("run", ["systemctl", "--user", "enable", "--now", f"{job['unit']}.timer"])]
    if platform == "darwin":
        p = home / "Library" / "LaunchAgents" / f"{job['label']}.plist"
        return [("write", p, launchd_plist(python, work, every=job["every"], job=job)),
                ("run", ["launchctl", "bootout", f"gui/{os.getuid()}/{job['label']}"]),
                ("run", ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(p)])]
    return []


def remove_plan(platform=None, home=None, job=NET):
    platform = platform or sys.platform
    home = Path(home or Path.home())
    if platform == "win32":
        return [("run", ["schtasks", "/Delete", "/TN", job["task"], "/F"])]
    if platform.startswith("linux"):
        d = home / ".config" / "systemd" / "user"
        return [("run", ["systemctl", "--user", "disable", "--now", f"{job['unit']}.timer"]),
                ("rm", d / "timers.target.wants" / f"{job['unit']}.timer"),        # where systemd was not reached
                ("rm", d / f"{job['unit']}.timer"), ("rm", d / f"{job['unit']}.service"),
                ("rm", home / ".local" / "share" / "systemd" / "timers" / f"stamp-{job['unit']}.timer")]
    if platform == "darwin":
        return [("run", ["launchctl", "bootout", f"gui/{os.getuid()}/{job['label']}"]),
                ("rm", home / "Library" / "LaunchAgents" / f"{job['label']}.plist")]
    return []


def windows_timers(run=fkproc.run):
    """The names of our timers. Names first: the full table of every task takes 8 s."""
    if run is fkproc.run and sys.platform != "win32":          # Linux and macOS have no schtasks
        return []
    try:
        out = run(["schtasks", "/Query", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout or ""
    except OSError:
        return []
    names = {r[0].strip("\\") for r in csv.reader(out.splitlines()) if r}
    return sorted(n for n in names if n.lower().startswith("fieldkit"))


_ONE_TASK = re.compile(r"<!--\s*\\(.+?)\s*-->\s*(<Task\b.*?</Task>)", re.S)


def timer_texts(run=fkproc.run):
    """{name: its task text} of every timer of ours, from ONE `schtasks /Query /XML ONE`; {} when it cannot be read.
    G19.132, measured 2026-12-29 on the owner's laptop: this call took 0.8 s and 0.2 CPU-seconds, the list of names 3 s
    and 0.65, the full table (`/V` for every task of the computer) 10 s and 3.7. So the text comes from here and `/V`
    is asked for our own timers only."""
    if run is fkproc.run and sys.platform != "win32":          # Linux and macOS have no schtasks
        return {}
    try:
        out = run(["schtasks", "/Query", "/XML", "ONE"], capture_output=True, text=True, errors="replace").stdout or ""
    except OSError:
        return {}
    return {n: xml for n, xml in _ONE_TASK.findall(out) if n.lower().startswith("fieldkit")}


def _text_of(name, run, texts=None):
    """The task text of one timer: from the one listing, else asked alone (a Windows reader: its callers ask
    `platform == "win32"` first, and a test hands in its own runner)."""
    if texts and name in texts:
        return texts[name]
    if run is fkproc.run and sys.platform != "win32":
        return ""
    try:
        return run(["schtasks", "/Query", "/TN", name, "/XML"], capture_output=True, text=True, errors="replace").stdout or ""
    except OSError:
        return ""


def _standing(here, texts, run):
    """-> the names of the timers to look at: those whose listed text matches `here`; with no listing, all of ours."""
    return [t for t in sorted(texts) if here.search(texts[t])] if texts else windows_timers(run)


def move_timers(old, new, platform=None, run=fkproc.run, home=None, scratch=None, texts=None):
    """Every timer of ours that stands in the working folder `old` is moved to the updated copy `new` -> [names].
    Each tool writes its own timer (thermal, link, capture, scorecard), and all of them ran the older code
    (2026-12-22). Only the folder changes: when it runs, as whom and what it starts stay as they were.
    `texts`: what `timer_texts` just read (Windows), so a timer that stands right starts no program."""
    platform = platform or sys.platform
    if not new or Path(old) == Path(new):
        return []
    was, now = escape(str(old)), escape(str(new))
    done = []
    if platform == "win32":
        keep = Path(scratch)
        # found in the text itself: a place counted in the lowered text is wrong when lowering changes a length
        here = re.compile(re.escape(f"<WorkingDirectory>{was}</WorkingDirectory>"), re.IGNORECASE)
        for n in _standing(here, texts, run):
            xml = _text_of(n, run)                   # what is written back is this timer's own text, asked alone
            if not here.search(xml):
                continue
            keep.mkdir(parents=True, exist_ok=True)
            f = keep / f"moved-{n.replace(' ', '-')}.xml"
            f.write_text(here.sub(lambda _m: f"<WorkingDirectory>{now}</WorkingDirectory>", xml).strip(), encoding="utf-16")
            r = run(["schtasks", "/Create", "/F", "/TN", n, "/XML", str(f)], capture_output=True, text=True, errors="replace")
            done.append(n if r.returncode == 0 else f"{n} NOT moved")
        return done
    home = Path(home or Path.home())
    mac = platform == "darwin"
    where = home / "Library" / "LaunchAgents" if mac else home / ".config" / "systemd" / "user"
    for f in sorted(where.glob("com.fieldkit.*.plist" if mac else "fieldkit*.service")):
        lines = f.read_text(encoding="utf-8").splitlines(keepends=True)
        moved = [x.replace(was, now) if x.strip() in (f"WorkingDirectory={was}", f"Environment=PYTHONPATH={was}",
                                                       f"<string>{was}</string>") else x for x in lines]
        if moved != lines:
            f.write_text("".join(moved), encoding="utf-8")
            done.append(f.name)
    if done and not mac:                             # macOS reads the file at the next login; nothing running is stopped
        run(["systemctl", "--user", "daemon-reload"], capture_output=True, text=True)
    return done


#: 0x800710E0: Windows refused a start because the last round still runs (a slow round, not a fault; G18.43).
#: Shown as an unsigned or a signed number. A timer that is really dead has no round in progress and none finished
#: lately: the keeper's own watchdog reads that, never this code.
BUSY = (0x800710E0, 0x800710E0 - 2**32)


def _windows_results(lines, texts, run):
    """-> [(name, last result)] of our timers. The last result stands only in the `/V` table: one short question per
    timer of ours costs a quarter of the processor time of the one table of every task on the computer (G19.132)."""
    return [(n, r[6]) for n in (sorted(texts) if texts else windows_timers(run))
            for r in csv.reader(lines("schtasks", "/Query", "/TN", n, "/FO", "CSV", "/V", "/NH")) if len(r) > 6]


def failing(platform=None, run=fkproc.run, texts=None):
    """The Fieldkit timers whose last start failed -> [(name, code)]. 2026-12-18 to 22 every Windows timer ended with
    code 1 in its first second and nobody was told. Running, not started yet and findings (3) are not failures,
    nor is a timer somebody switched off: it keeps the code of its last run for months.
    Columns are read by position: Windows translates their names. `texts`: as in `move_timers`."""
    platform = platform or sys.platform

    def lines(*args):
        try:
            return (run(list(args), capture_output=True, text=True, errors="replace").stdout or "").splitlines()
        except OSError:
            return []
    if platform == "win32":
        rows = _windows_results(lines, texts, run)
    elif platform == "darwin":
        rows = [(r[2], r[1]) for r in map(str.split, lines("launchctl", "list")) if len(r) == 3 and r[2].startswith("com.fieldkit.")]
    else:
        rows = [(r[0], "1") for r in map(str.split, lines("systemctl", "--user", "list-units", "--failed", "--plain",
                                                           "--no-legend", "fieldkit-*")) if r]
    bad = {(n, c) for n, c in rows if c.lstrip("-").isdigit() and int(c) not in (0, 3) and not 267008 <= int(c) <= 267014
           and int(c) not in BUSY}
    if platform == "win32":
        off = re.compile(r"<Settings>(?:(?!</Settings>).)*<Enabled>false</Enabled>", re.S)
        bad = {(n, c) for n, c in bad if not off.search(_text_of(n, run, texts))}
    return sorted(bad)


def apply(steps, run=fkproc.run, say=print):
    """Carry the steps out. -> 0, or 1 when a command failed (launchctl bootout of a missing agent is not a failure)."""
    rc = 0
    for s in steps:
        if s[0] in ("write", "write-utf16"):
            s[1].parent.mkdir(parents=True, exist_ok=True)
            s[1].write_text(s[2], encoding="utf-16" if s[0] == "write-utf16" else "utf-8")
            say(f"wrote {s[1]}")
        elif s[0] == "rm":
            if s[1].exists():
                s[1].unlink()
                say(f"removed {s[1]}")
        else:
            r = run(s[1], capture_output=True, text=True)
            ok = r.returncode == 0 or "bootout" in s[1]
            say(f"{'ran' if ok else 'FAILED'}: {' '.join(s[1])}" + ("" if ok else f"  ({(r.stderr or r.stdout).strip()[:200]})"))
            rc = rc or (0 if ok else 1)
    return rc


def differs(steps):
    """Does a file this version writes for a timer differ from the one on disk, or is it missing?"""
    for s in steps or []:
        if s[0] in ("write", "write-utf16"):
            try:
                if Path(s[1]).read_text(encoding="utf-16" if s[0] == "write-utf16" else "utf-8") != s[2]:
                    return True
            except (OSError, UnicodeError):
                return True
    return False


def task_listing(run=fkproc.run):
    """ONE `schtasks /Query` for every task -> {name: status lower-cased}, or None when it cannot be read (G19.511)."""
    import csv
    if sys.platform != "win32":
        return None   # Linux and macOS ask systemd and launchd, one unit at a time (scheduled)
    try:
        r = run(["schtasks", "/Query", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace")
    except OSError:
        return None
    if r.returncode != 0:
        return None
    return {row[0].lstrip("\\"): row[-1].lower() for row in csv.reader((r.stdout or "").splitlines()) if len(row) >= 3}


def enabled(job, platform=None, run=fkproc.run, home=None, listing=None):
    """True when the timer exists AND is switched on. `scheduled` reads a disabled Windows task as installed (`capture
    off` disables the task and leaves it); writing that task again would switch it on (G19.130)."""
    platform = platform or sys.platform
    if platform == "win32" and listing is not None:
        return job["task"] in listing and "disabled" not in listing[job["task"]]
    if platform == "win32":
        try:
            r = run(["schtasks", "/Query", "/TN", job["task"], "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace")
        except OSError:
            return False
        return r.returncode == 0 and "disabled" not in (r.stdout or "").lower()
    return scheduled(platform, run, home, job)[0]


def follow_update(apply_fn=None, listing=None):
    """The comms check, the resource watch, the scorecard, the capture scan and the thermal keeper follow an update as the
    keeper's own timer does: a timer that is on and was written by an older version is written again (2026-12-22: both
    still stood in the older working folder). One that the person never switched on, switched off (disabled) or removed
    stays exactly as it is (G19.130). -> [the names written again]."""
    from ..capture.switch import CAPTURE_JOB, python_exe
    from ..thermal import keeper as thermal
    from ..core import settings
    from ..hog import install as hog
    from ..lifecycle.scorecard import JOB as card
    py, root = python_exe(), settings.state_root()
    state = Path(root) / "state" / "coordination"
    out = []
    memo = {} if listing is None else {"v": listing}   # a caller that already read the listing hands it in (G19.511)

    def ls():   # one ask for all five timers, and only when a timer may need writing (a quiet round starts nothing)
        if "v" not in memo:
            memo["v"] = task_listing() if sys.platform == "win32" else None
        return memo["v"]
    for name, steps, on in (
            (NET["task"], plan(python=py, root=root, state=state), lambda: scheduled(listing=ls())[0]),
            (hog.TASK, hog.plan(python=py, root=root), lambda: hog.scheduled()[0]),
            (card["task"], plan(python=py, root=root, state=state, job=card), lambda: scheduled(job=card, listing=ls())[0]),
            (CAPTURE_JOB["task"], plan(python=py, root=root, state=state, job=CAPTURE_JOB), lambda: enabled(CAPTURE_JOB, listing=ls())),
            (thermal.TASK, thermal.steps(py, root), lambda: enabled(thermal.JOB, listing=ls()))):
        if differs(steps) and on():
            rc = (apply_fn or (lambda s: apply(s, say=lambda *_: None)))(steps)
            out.append(name + ("" if rc == 0 else " NOT written"))
    return out + (own_startup() if out else [])


def own_startup(read=None):
    """Right after an update wrote timers again, and only then: Fieldkit's own entries that start with the computer,
    against its own rule (who/startup.py; 2026-12-25: a weekly job kept its logon trigger for days and nobody looked).
    -> the lines for the keeper's log; nothing where there is no reader."""
    from ..who import startup
    try:
        return ["CHECK " + f for f in startup.findings((read or startup.read)()[0])]
    except Exception:
        return []


def run_now(job, platform=None, run=fkproc.run, resting_ok=False):
    """Ask the scheduler to start `job` now, the way its timer starts it: the same program, folder, user and priority.
    One start, not waited for; while a round still runs it changes nothing (IgnoreNew, a unit already active, and the
    round's own lock). A job naming its `loop` is not started while that loop rests (hog rest_left), unless the
    caller says `resting_ok`: the keeper's pass at a job's end still fills the free place while its round rests
    (2026-12-29: the ask was refused and the place waited for the timer; gaps of 33 minutes between refills).
    -> True when the scheduler took the order."""
    platform = platform or sys.platform
    if job.get("loop") and not resting_ok:  # G19.465: a loop that still rests is not started: its round would be skipped in silence
        from ..hog import registry
        line = registry.rest_line(job["loop"])
        if line:
            print(line, file=sys.stderr)
            return False
    cmd = (["schtasks", "/Run", "/TN", job["task"]] if platform == "win32" else
           ["systemctl", "--user", "start", "--no-block", f"{job['unit']}.service"] if platform.startswith("linux") else
           ["launchctl", "kickstart", f"gui/{getattr(os, 'getuid', int)()}/{job['label']}"] if platform == "darwin" else None)
    try:
        return bool(cmd) and run(cmd, capture_output=True, text=True, timeout=30).returncode == 0   # waiter: only this ask gives up
    except (OSError, subprocess.SubprocessError):
        return False


def _win_task(job, run, listing):
    if sys.platform != "win32" and listing is None:   # a Windows reader: nothing to ask elsewhere
        return False, "not a Windows computer"
    ok = job["task"] in listing if listing is not None else run(
        ["schtasks", "/Query", "/TN", job["task"]], capture_output=True, text=True).returncode == 0
    return ok, f"task {job['task']!r} " + ("installed" if ok else "not installed")


def scheduled(platform=None, run=fkproc.run, home=None, job=NET, listing=None):
    """-> (installed?, detail). `listing` (task_listing) answers a Windows ask with no program started."""
    platform = platform or sys.platform
    try:
        if platform == "win32":
            return _win_task(job, run, listing)
        if platform.startswith("linux"):
            r = run(["systemctl", "--user", "is-enabled", f"{job['unit']}.timer"], capture_output=True, text=True)
            return r.returncode == 0, f"{job['unit']}.timer {(r.stdout or '').strip() or 'not installed'}"
        if platform == "darwin":
            p = Path(home or Path.home()) / "Library" / "LaunchAgents" / f"{job['label']}.plist"
            return p.is_file(), f"{p} " + ("present" if p.is_file() else "missing")
    except OSError as e:
        return False, str(e)
    return False, f"{platform}: no schedule built for this OS"
