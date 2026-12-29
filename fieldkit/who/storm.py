"""who storm: in a stretch of time, who started the most programs, and which question was asked again and again.

Owner, 2026-12-25: ten minutes after logon the laptop was at 60% processor. 3,764 programs had started, 2,811 of them
git, and it took a model about ten hand-written probes of the Windows process records to name the three causes. This
is those probes as one command: a person with no model reads the same answer.

Sources, each said by name when it is absent (the answer names the one it used):
  sysmon    Windows: Sysmon event 1 when Sysmon runs and kept records for the stretch; it keeps parents and command
            lines without the Security audit setting, so it is asked first.
  loops     state/hog/loops.jsonl: what every Fieldkit loop paid per round, the programs it started included. Every
            system, no rights.
  starts    Windows: Security record 4688 (a program start, with its command line and its parent), read for the
            stretch only and one record at a time. Linux: auditd through `ausearch`, when it is installed.
  shapes    the command lines with folders, numbers and hashes taken out: `git -C wt-job-1 status` and
            `git -C wt-job-2 status` are one shape, asked twice.
"""
from __future__ import annotations

import collections
import json
import re
import subprocess
import sys
import time
from pathlib import Path

MINUTES = 10                 # the stretch read when none is given
NEAR_START = 30 * 60         # seconds after the computer started in which a storm is most likely what starts with it
TOP = 12                     # lines shown per table
REPEATED = 10                # a shape started this often in the stretch is "the same question, asked again"
SHAPE_CHARS = 110
FOLDER = re.compile(r"""(?:[A-Za-z]:|\\\\\?\\?)?(?:[\\/][^\\/\s"']+)+[\\/]""")
QUOTED = re.compile(r'"([^"]*)"')
WORD = re.compile(r"\b(?=(?:[A-Za-z_.-]*\d){3})[0-9A-Za-z_.-]{4,}\b")   # three digits or more: an id, a hash, a pid
EXE = re.compile(r"^(\S+?)\.exe\b", re.I)

# One line per record, tab-separated: seconds since 1970, program, parent, command line. Properties of a 4688 record:
# 5 NewProcessName, 8 CommandLine, 13 ParentProcessName.
PS_4688 = r"""
$ErrorActionPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$a=[DateTimeOffset]::FromUnixTimeSeconds(%FROM%).LocalDateTime
$b=[DateTimeOffset]::FromUnixTimeSeconds(%TO%).LocalDateTime
Get-WinEvent -FilterHashtable @{LogName='Security';Id=4688;StartTime=$a;EndTime=$b} | %{
 $p=$_.Properties
 [Console]::Out.WriteLine(("{0}`t{1}`t{2}`t{3}" -f ([DateTimeOffset]$_.TimeCreated).ToUnixTimeSeconds(),
  [string]$p[5].Value, [string]$p[13].Value, (([string]$p[8].Value) -replace '\s+',' '))) }
"""


def base(path) -> str:
    """The program's own name: no folder, lower case."""
    return re.split(r"[\\/]", str(path or "").strip().strip('"'))[-1].lower()


def shape(cmd) -> str:
    """Pure: a command line with what differs between two askings taken out, so the same question counts as one.
    Folders go, a quoted path keeps its last name, a word with three digits or more (a job id, a hash, a pid) becomes
    N, and the program is named without `.exe`."""
    s = QUOTED.sub(lambda m: base(m.group(1)) or '""', str(cmd or ""))
    s = FOLDER.sub("", s)
    s = WORD.sub("N", s)
    return EXE.sub(r"\1", re.sub(r"\s+", " ", s).strip())[:SHAPE_CHARS]


def parse(line):
    """One tab-separated record -> {t, name, parent, cmd}, or None for a line that is not one."""
    part = str(line).rstrip("\r\n").split("\t", 3)
    if len(part) < 4 or not part[0].isdigit():
        return None
    return {"t": int(part[0]), "name": base(part[1]), "parent": base(part[2]), "cmd": part[3]}


# Sysmon event 1 properties: 4 Image, 10 CommandLine, 20 ParentImage. Same tab-separated line as PS_4688.
PS_SYSMON = PS_4688.replace("LogName='Security';Id=4688", "LogName='Microsoft-Windows-Sysmon/Operational';Id=1") \
    .replace("$p[5]", "$p[4]").replace("$p[13]", "$p[20]").replace("$p[8]", "$p[10]")


def windows_lines(start, end, popen=None, script=PS_4688):
    """The 4688 records of the stretch (or Sysmon's, with `script=PS_SYSMON`), one line at a time (the whole stretch is
    never held in memory)."""
    import base64
    from fieldkit import proc as fkproc
    if sys.platform != "win32":                       # PowerShell is the Windows path; Linux reads auditd (audit_lines)
        return
    script = script.replace("%FROM%", str(int(start))).replace("%TO%", str(int(end)))
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    p = (popen or fkproc.Popen)(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace")
    try:
        yield from p.stdout
    finally:
        p.wait()


def audit_line(ln):
    """Pure: one EXECVE record of auditd -> the tab-separated line, or None for any other record."""
    m = re.search(r"msg=audit\((\d+)\.\d+:\d+\)", ln)
    words = [w.strip('"') for w in re.findall(r"\ba\d+=(\S+)", ln)]
    if not (m and words and "type=EXECVE" in ln):
        return None
    return f"{m.group(1)}\t{words[0]}\t\t{' '.join(words)}"


def audit_lines(start, end, run=None, which=None):
    """Linux: the exec records auditd kept, as the same tab-separated lines. Nothing when `ausearch` is absent.
    A record reads `type=EXECVE msg=audit(1494181200.123:4567): argc=3 a0="ls" a1="-l" a2="/tmp"`; it names no parent."""
    import shutil
    from fieldkit import proc as fkproc
    if not (which or shutil.which)("ausearch"):
        return
    stamp = [time.strftime("%m/%d/%Y %H:%M:%S", time.localtime(t)).split() for t in (start, end)]
    try:                                              # ended only when it stands still, never for being slow
        r = (run or fkproc.run)(["ausearch", "-m", "EXECVE", "--start", *stamp[0], "--end", *stamp[1]],
                                capture_output=True, text=True, errors="replace", timeout=120, moving=True)
    except subprocess.TimeoutExpired:
        return
    yield from filter(None, map(audit_line, (r.stdout or "").splitlines()))


def summarize(events, top=TOP, repeated=REPEATED) -> dict:
    """Pure: count a stream of starts. -> total, the busiest minute, the parents, the shapes, and the shapes one
    parent started `repeated` times or more. Memory: one counter per distinct parent and shape, never the records."""
    total, minute, first_t = 0, collections.Counter(), None
    parents, shapes = collections.Counter(), {}
    for ev in events:
        total += 1
        first_t = ev["t"] if first_t is None else min(first_t, ev["t"])
        minute[ev["t"] // 60] += 1
        parents[ev["parent"] or "?"] += 1
        shapes.setdefault(shape(ev["cmd"]) or ev["name"], collections.Counter())[ev["parent"] or "?"] += 1
    peak = max(minute.items(), key=lambda kv: kv[1], default=(0, 0))
    rows = sorted((asker(s, by) for s, by in shapes.items()), key=lambda r: -r["count"])[:top]
    return {"total": total, "first_t": first_t, "peak": peak[1], "peak_at": time.strftime("%H:%M", time.localtime(peak[0] * 60)) if total else "",
            "parents": [{"parent": p, "count": n} for p, n in parents.most_common(top)],
            "shapes": rows, "repeated": [r for r in rows if r["count"] >= repeated]}


def asker(text, by) -> dict:
    """Pure: who asked this shape, and how often. A program that starts itself again with the same words (Windows
    `git.exe` starts the real `git.exe`) is one asking, not two: the asker is the other parent when there is one."""
    own = text.split(" ", 1)[0].lower()
    others = {p: n for p, n in by.items() if EXE.sub(r"\1", p) != own} or by
    parent, count = max(others.items(), key=lambda kv: kv[1])
    return {"parent": parent, "shape": text, "count": count}


def loop_records(path):
    """The records of the loop file, one at a time. A line that is not a record is passed over; no file, no records."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    yield r
    except OSError:
        return


def paid(one, r):
    """Add one round's record to what its loop paid in the stretch."""
    one["rounds"] += 1
    one["cpu_s"] = max(one["cpu_s"], float(r.get("cpu_s") or 0))
    if "starts" in r:                                 # a record older than the counting (G19.126) has none: not 0
        one["starts"] = max(one["starts"] or 0, int(r.get("procs") or r.get("starts") or 0))


def loops(start, end, path=None) -> list[dict]:
    """What each Fieldkit loop paid in the stretch (state/hog/loops.jsonl): rounds, the dearest round's CPU seconds
    and the most programs one round started, theirs included."""
    from fieldkit.core import settings
    seen = {}
    for r in loop_records(Path(path) if path else Path(settings.state_root()) / "state" / "hog" / "loops.jsonl"):
        if start <= float(r.get("t") or 0) <= end:
            paid(seen.setdefault(r.get("name") or "?", {"rounds": 0, "cpu_s": 0.0, "starts": None}), r)
    return sorted(({"loop": k, **v} for k, v in seen.items()), key=lambda r: -(r["starts"] or 0))


def choose_source(start, end, plat, sysmon=None):
    """-> (name, lines): on Windows Sysmon's records when it kept any for the stretch, else Security 4688 (Windows) or
    auditd (Linux). Only the first Sysmon line is read to decide; the rest streams."""
    import itertools
    if plat == "win32":
        it = iter((sysmon or (lambda a, b: windows_lines(a, b, script=PS_SYSMON)))(start, end))
        first = next(it, None)
        if first is not None:
            return "sysmon", itertools.chain([first], it)
        return "security 4688", windows_lines(start, end)
    return "auditd", audit_lines(start, end)


def records(start, end, platform=None):
    """The program starts this computer kept for the stretch, as tab-separated lines (Sysmon's first when it kept any)."""
    return choose_source(start, end, platform or sys.platform)[1]


def storm(minutes=MINUTES, at=None, top=TOP, platform=None, lines=None, loops_path=None, now=None, boot=None,
          sysmon=None) -> dict:
    """The answer for one stretch: `minutes` long, ending now, or starting at `at` (seconds since 1970)."""
    plat = platform or sys.platform
    start = float(at) if at is not None else (now or time.time()) - minutes * 60
    end = start + minutes * 60
    name, src = ("given", lines) if lines is not None else choose_source(start, end, plat, sysmon)
    out = summarize((ev for ev in map(parse, src) if ev), top=top)
    out.update(source=name, start=start, end=end, minutes=minutes, loops=loops(start, end, loops_path), missing=[],
               hints=near_start(start, end, boot))
    out["missing"] = absent(out, name, start, plat)
    return out


def absent(out, name, start, plat) -> list:
    """What is missing from the answer, in words: a late Sysmon, no start record, no loop cost."""
    miss = []
    if name == "sysmon" and out["total"] and out["first_t"] - start > 120:
        miss.append("Sysmon's first record is %d minutes after the stretch began: it may have started late, so the "
                    "count is too low (the Security record 4688 may cover the start)" % ((out["first_t"] - start) // 60))
    if not out["total"]:
        miss.append(
            "Windows kept no program-start record for this stretch (auditing is off, or the log already rolled over): "
            "fieldkit who setup" if plat == "win32" else
            "this system kept no program-start records (auditd is not installed): the loops table is the answer")
    if not out["loops"]:
        miss.append("no Fieldkit loop wrote its cost in this stretch (state/hog/loops.jsonl)")
    return miss


def near_start(start, end, boot=None) -> list:
    """A stretch that touches the first half hour after the computer started points to the list of what starts with it."""
    if boot is None:
        try:
            import psutil
            boot = psutil.boot_time()
        except Exception:
            return []
    if start <= boot + NEAR_START and end >= boot:
        return ["this stretch is within 30 minutes of the computer's start: fieldkit who startup lists what starts with it"]
    return []


def when(text, now=None) -> float:
    """`HH:MM` today or `YYYY-MM-DD HH:MM` -> seconds since 1970. ValueError says the two shapes."""
    text = str(text).strip()
    for fmt, day in (("%Y-%m-%d %H:%M", ""), ("%Y-%m-%d %H:%M", time.strftime("%Y-%m-%d ", time.localtime(now)))):
        try:
            return time.mktime(time.strptime(day + text, fmt))
        except ValueError:
            continue
    raise ValueError(f"{text!r} is not a time: write 12:04 (today) or 2026-12-25 12:04")


def stretch_words(start, end) -> str:
    """The same stretch as `--at` and `--minutes`, in whole minutes, never shorter than it."""
    first = int(start // 60) * 60
    return (f'--at "{time.strftime("%Y-%m-%d %H:%M", time.localtime(first))}" '
            f"--minutes {max(1, int(-(-(end - first) // 60)))}")


def table(out, title, rows):
    """A title and its rows, or nothing when there are no rows."""
    if rows:
        out(title)
    for x in rows:
        out("  " + x)


def loop_text(x) -> str:
    n = "not counted" if x["starts"] is None else f"{x['starts']} programs"
    return f"{x['rounds']:>3} x  {x['cpu_s']:>6.1f} s  {n:>14}  {x['loop']}"


def plain_line(r) -> str:
    """One plain line: starts a second over the stretch and who made the most."""
    secs = max(1.0, (r["end"] - r["start"]))
    rate = r["total"] / secs
    top = r["parents"][0] if r["parents"] else None
    who = f"; most by {top['parent']} ({top['count']} of {r['total']})" if top else ""
    return f"  In plain words: {rate:.2f} programs started a second on average{who}"


def say(r, out=print):
    """The answer first, then at most three tables, each under its plain question."""
    span = f"{time.strftime('%H:%M', time.localtime(r['start']))} to {time.strftime('%H:%M', time.localtime(r['end']))}"
    out(f"{r['total']} programs started from {span}" + (f"; the busiest minute, {r['peak_at']}, had {r['peak']}"
                                                         if r["total"] else ""))
    out(plain_line(r))
    out(f"  Source: {r.get('source', '?')}")
    table(out, "Which Fieldkit loop paid for them (rounds, CPU seconds of the dearest round, programs in one round):",
          [loop_text(x) for x in r["loops"]])
    table(out, "Who started them:", [f"{x['count']:>5}  {x['parent']}" for x in r["parents"]])
    table(out, "The same question, asked again and again (its answer is worth keeping):",
          [f"{x['count']:>5}  {x['parent']} -> {x['shape']}" for x in r["repeated"]])
    for m in r["missing"] + r.get("hints", []):
        out(f"  NOTE: {m}")
    first = (r["repeated"] or r["shapes"] or [{}])[0].get("parent")
    out(f"NEXT: fieldkit who started {first} {stretch_words(r['start'], r['end'])}" if first and first != "?" else "NEXT: fieldkit hog check")
