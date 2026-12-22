# Version: 1.0.0 · updated 26-12-20
"""Every job carries a deterministic acceptance command (plan G15.4; mistake job.brief-without-acceptance).

A brief is a suggestion; a command is a fact. `task start` needs one, from `--accept CMD` or an `ACCEPT:` line in the
brief, and `task report --status done` runs it itself: done is recorded only on exit 0. No model, no network.
Research jobs with no code may write `ACCEPT: file PATH exists` (checked here, the same on Windows and Linux).
"""
import os
import re
from pathlib import Path

LINE = re.compile(r"^\s*ACCEPT:\s*(.+?)\s*$", re.M)
FILE = re.compile(r"^file\s+(.+?)\s+exists$", re.I)

EXAMPLE = 'ACCEPT: python -m pytest tests/test_x.py -q      (or: ACCEPT: file reports/answer.md exists)'


def find(text):
    """-> the command of the last ACCEPT: line in the brief, or ''."""
    hits = LINE.findall(text or "")
    # `CMD` in backticks is how a brief writes a command: the marks are not part of it (2026-12-22: a finished job
    # was sent back because no program is called "`python")
    return plain(hits[-1]) if hits else ""


_TICKS = re.compile(r"^(`+)(.+?)\1$", re.S)


def plain(cmd):
    """-> the command without the Markdown backticks a brief wraps it in; a command that merely holds one is kept."""
    cmd = (cmd or "").strip()
    m = _TICKS.match(cmd)
    return m.group(2).strip() if m and "`" not in m.group(2) else cmd


def refusal():
    return ("the brief has no acceptance command. A brief alone is a suggestion the worker may skip; a command that "
            "must exit 0 is not. Add one line to the brief, or pass --accept CMD. Example: " + EXAMPLE)


def run(cmd, cwd=None, runner=None, timeout=900):
    """-> (ok, text). `file PATH exists` is checked directly; anything else runs through roles.run_acceptance."""
    cmd = plain(cmd)
    m = FILE.match(cmd)
    if m:
        p = Path(m.group(1).strip("\"'"))
        p = p if p.is_absolute() else Path(cwd or os.getcwd()) / p
        return p.is_file() and p.stat().st_size > 0, f"file {p} " + ("exists" if p.is_file() else "is missing")
    from . import roles
    kw = {"run": runner} if runner else {}
    ok, text = roles.run_acceptance(cmd, cwd, timeout=timeout, **kw)
    return bool(ok), text
