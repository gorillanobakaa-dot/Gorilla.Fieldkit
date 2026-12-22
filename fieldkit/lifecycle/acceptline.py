# Version: 1.0.1 · updated 26-12-22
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
WRAPPED = re.compile(r"^`+([^`]+)`+$")

EXAMPLE = 'ACCEPT: python -m pytest tests/test_x.py -q      (or: ACCEPT: file reports/answer.md exists)'


def plain(cmd):
    """-> CMD without the Markdown backticks around it. A brief is Markdown, so its author writes ACCEPT: `python -m x`;
    with no shell the backtick became part of the program's name (2026-12-22: WinError 2, finished work sent back
    twice). Backticks inside a command are left alone."""
    cmd = (cmd or "").strip()
    m = WRAPPED.match(cmd)
    return m.group(1).strip() if m else cmd


def find(text):
    """-> the command of the last ACCEPT: line in the brief, or ''."""
    hits = LINE.findall(text or "")
    return plain(hits[-1]) if hits else ""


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
