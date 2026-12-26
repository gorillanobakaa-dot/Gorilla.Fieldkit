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
    return hits[-1].strip("`").strip() if hits else ""


def refusal():
    return ("the brief has no acceptance command. A brief alone is a suggestion the worker may skip; a command that "
            "must exit 0 is not. Add one line to the brief, or pass --accept CMD. Example: " + EXAMPLE)


# fieldkit, fk, a full path to either, or PYTHON -m fieldkit (each may stand in quotes)
GENERAL = re.compile(r"""^\s*(?:(?:"[^"]*"|\S+)(?:\s+-(?!m\s)\S+)*\s+-m\s+fieldkit|"[^"]*\b(?:fieldkit|fk)(?:\.\w+)?"|"""
                     r"""(?:\S*[\\/])?(?:fieldkit|fk)(?:\.\w+)?)\s+integration\s+check\b""", re.I)


def general_warning(cmd):
    """G19.171: -> one line when the acceptance command is only the general check (it says nothing about the row), else ''."""
    if cmd and GENERAL.match(cmd):
        return (f"the acceptance command `{cmd.strip()}` is only the general check: it proves nothing about this row; "
                "name a command that fails until the row's own point is built")
    return ""


def run(cmd, cwd=None, runner=None, timeout=900):
    """-> (ok, text). `file PATH exists` is checked directly; anything else runs through roles.run_acceptance."""
    m = FILE.match(cmd.strip())
    if m:
        p = Path(m.group(1).strip("\"'"))
        p = p if p.is_absolute() else Path(cwd or os.getcwd()) / p
        return p.is_file() and p.stat().st_size > 0, f"file {p} " + ("exists" if p.is_file() else "is missing")
    from . import roles
    kw = {"run": runner} if runner else {}
    ok, text = roles.run_acceptance(cmd, cwd, timeout=timeout, **kw)
    return (ok if ok == roles.UNFINISHED else bool(ok)), text
