"""The temperature journal: the CPU temperature on disk every 30 s, kept 7 days, so a crash has a record.

Crash 2026-10-27 ~04:14: the laptop lost power under load and NO temperature record existed for 03:30-04:15 (the hog's
samples carried none, the guard printed to its own output only). Owner, verbatim: "jurnal de temperatura".

    fieldkit thermal journal            loop forever: one line every 30 s to state/thermal/journal-YYYY-MM-DD.csv

A line: ISO time, CPU C, the fan control's Switch C (its max over the EC sensors; sensor 11 `pwr` reads a
constant 66, so this column never drops below 66 and says nothing about the CPU), load %, fan level, rpm, mode (Gorilla TPFanControl's status file).
Each line is flushed and fsynced, so the last line before a power cut is on disk. Day files older than 7 days are
removed (the journal's own files only, by their name pattern).
"""
import os
import re
import time
from pathlib import Path

INTERVAL_S = 30
KEEP_DAYS = 7
NAME = re.compile(r"^journal-(\d{4}-\d{2}-\d{2})\.csv$")
#: the timer that keeps it running (fieldkit/portable/manifest.yaml): a start is refused while it runs
JOB = {"task": "Fieldkit thermal journal", "unit": "fieldkit-thermal-journal", "label": "com.fieldkit.thermal-journal",
       "args": ["-m", "fieldkit", "thermal", "journal"], "every": 5, "limit": 0,
       "what": "fieldkit thermal journal: the processor temperature on disk every 30 s, so a crash has a record"}
HEADER = "time,cpu_c,max_c,load_pct,fan,rpm,mode\n"


def folder():
    from ..core import settings
    return settings.state_root() / "state" / "thermal"


def line(s, now=None):
    """status dict (buildguard.read_status) -> one CSV line; a missing status is a line that says so."""
    t = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))
    if not s:
        return f"{t},,,,,,no-status\n"
    return f"{t},{s.get('t', s.get('cpu', ''))},{s.get('max', '')},{s.get('load', '')},{s.get('fan', '')}," \
           f"{s.get('rpm', '')},{s.get('mode', '')}\n"


def write(d, text, now=None):
    p = Path(d) / f"journal-{time.strftime('%Y-%m-%d', time.localtime(now))}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with open(p, "a", encoding="ascii", newline="") as f:
        if new:
            f.write(HEADER)
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    return p


def prune(d, now=None, keep_days=KEEP_DAYS):
    """Remove the journal's own day files older than keep_days. -> the names removed."""
    cut = time.strftime("%Y-%m-%d", time.localtime((now or time.time()) - keep_days * 86400))
    gone = []
    for p in Path(d).glob("journal-*.csv"):
        m = NAME.match(p.name)
        if m and m.group(1) < cut:
            p.unlink()
            gone.append(p.name)
    return gone


def _fresh(max_age_s=60):
    """The fan control's status file was written in the last minute. 2026-10-28: after the rollback to gorilla.3
    (which writes no status file) the journal kept copying gorilla.5's last file as if it were live."""
    from .buildguard import STATUS
    try:
        return time.time() - Path(STATUS).stat().st_mtime <= max_age_s
    except OSError:
        return False


def _has_timer():
    from ..zero import schedule
    return schedule.scheduled(job=JOB)[0]


def run(d=None, interval=INTERVAL_S, read=None, sleep=time.sleep, ticks=None, code=None):
    from .. import standing
    from .buildguard import read_status
    code = code or standing.Code(120)                  # once an hour, with the prune: an update replaced its code?
    d, read = d or folder(), read or (lambda: read_status() if _fresh() else None)
    n = 0
    while code.goes_on(n, ticks):
        write(d, line(read()))
        if n % 120 == 0:
            prune(d)
        n += 1
        if ticks is None or n < ticks:
            sleep(interval)
    if not _has_timer():                               # a timer starts the next one by itself: never two journals
        code.hand_over()
    return n
