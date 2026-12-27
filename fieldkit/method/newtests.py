"""The tests a change adds or edits run once before the push (owner, 2026-12-25; plan G19.159 part 4).

The rule TESTS ONCE stands: the test suite runs in GitHub CI, never on the computer. This is its one exception, and
its limits are in code so it cannot grow:

  only test functions whose own lines the branch added or edited (never a whole file, never the suite)
  at most MOST of them, in one process, for at most LIMIT_S seconds
  over a limit, without pytest, or when the run could not be judged: nothing is refused, CI decides

Only a test that ran here and failed refuses the push, with its name and the first line of the failure.
2026-12-25: a test that said `2 == 1` was sent three times by repair jobs; each time CI needed half an hour to say so.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

from .. import proc as fkproc

MOST = 12          # test functions per push; a change that edits more is CI's work
LIMIT_S = 60       # seconds for all of them together, one process (a 2010 laptop: 2 cores, 4 GB)

_FILE = re.compile(r"^\+\+\+ b/(tests/\S*test_\w+\.py)\s*$")
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def changed_lines(diff: str) -> dict:
    """`git diff -U0` text -> {test file: the line numbers the branch added or edited}."""
    out, here = {}, None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            m = _FILE.match(line)
            here = m.group(1) if m else None
        elif here and (m := _HUNK.match(line)):
            first, count = int(m.group(1)), int(m.group(2) or 1)
            out.setdefault(here, set()).update(range(first, first + count))
    return {f: n for f, n in out.items() if n}


def tests_at(source: str, lines) -> list:
    """-> the test functions (`test_x`, `TestY::test_x`) whose own lines are among LINES. A helper is no test."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found = []
    def look(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                look(node.body, node.name + "::")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                top = min([node.lineno] + [d.lineno for d in node.decorator_list])
                if any(top <= n <= (node.end_lineno or node.lineno) for n in lines):
                    found.append(prefix + node.name)
    look(tree.body)
    return found


def chosen(root, base="main", run=fkproc.run) -> list:
    """-> the pytest ids this push runs: `tests/x.py::test_y`, never more than MOST, never a file alone."""
    r = run(["git", "-C", str(root), "diff", "-U0", f"origin/{base}...HEAD", "--", "tests"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        return []
    ids = []
    for rel, lines in sorted(changed_lines(r.stdout or "").items()):
        try:
            source = (Path(root) / rel).read_text(encoding="utf-8")
        except OSError:
            continue
        ids += [f"{rel}::{name}" for name in tests_at(source, lines)]
    return ids[:MOST]


def _failure(text: str) -> str:
    rows = [x.strip() for x in text.splitlines()]
    named = [x for x in rows if x.startswith(("FAILED ", "ERROR "))][:3]
    why = next((x for x in rows if x.startswith("E ")), "")
    return "; ".join(named + ([why] if why else [])) or (rows[-1] if rows else "it failed")


_SKIPPED = re.compile(r"^(\S+::\S+) SKIPPED(?: \((.*?)\))?", re.M)


def skipped(text: str) -> list:
    """-> `id (reason)` for each test pytest -v reports as skipped on this computer."""
    return [f"{i} ({(why or 'no reason').strip()[:60]})" for i, why in _SKIPPED.findall(text)]


# a test that asks for a console fails where there is none (the merge queue, a service): the test's own OSError line
# says WinError 50 or ENOTTY. An assertion that merely says "terminal", or another WinError, is a real failure.
_NO_CONSOLE = re.compile(r"^E\s+OSError: (?:\[WinError 50\]|\[Errno 25\] Inappropriate ioctl)", re.M)


def needs_console(text: str) -> bool:
    """True when the failure is the lack of a console, which no test can answer (G19.172)."""
    return bool(_NO_CONSOLE.search(text))


_ONLY_HERE = re.compile(r"^E\s+(?:ModuleNotFoundError|ImportError|FileNotFoundError)\b", re.M)


def only_here(text: str) -> bool:
    """True when the failure is an import or path error and no assertion failed (G19.300: such a failure exists
    only on this computer, as the gate's fix text says)."""
    return bool(_ONLY_HERE.search(text)) and not re.search(r"^E\s+(?:AssertionError|assert )", text, re.M)


def _first_failed(out: str) -> str:
    return next((x.split()[1] for x in out.splitlines() if x[:6] in ("FAILED", "ERROR ")), "")


def _console_only(r, ids, out):
    """-> the test that failed only for lack of a console, else ''."""
    bad = _first_failed(out)
    return bad if r.returncode == 1 and bad in ids and needs_console(out) else ""


def _run_chosen(root, ids, run):
    """-> (the run that ended the loop, the notes). A test that failed only for lack of a console is named, left out,
    and the rest runs again inside the same time limit; any other failure ends the loop."""
    import time
    end, notes = time.monotonic() + LIMIT_S, []
    while ids:
        left = end - time.monotonic()
        if left <= 0:
            return None, notes
        r = run([sys.executable, "-m", "pytest", "-v", "-x", "-p", "no:cacheprovider", *ids], cwd=str(root),
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=left if notes else LIMIT_S, stdin=subprocess.DEVNULL)
        out = (r.stdout or "") + (r.stderr or "")
        bad = _console_only(r, ids, out)
        if not bad:
            return r, notes
        notes.append(f"{bad} (needs a console)")
        ids = [i for i in ids if i != bad]
    return None, notes


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: None (pass, or nothing this computer can judge) or the test that failed here."""
    import importlib.util
    ids = chosen(root, base, run)
    if not ids or importlib.util.find_spec("pytest") is None:
        return None
    try:
        r, notes = _run_chosen(root, ids, run)
    except (subprocess.TimeoutExpired, OSError):
        return None                                   # slow is not wrong: CI decides
    return _verdict(r, notes)


def _verdict(r, notes):
    """-> the gate's answer from the last run R and the tests left out for lack of a console."""
    note = ("NOTE: not checked on this computer, CI decides: " + "; ".join(notes)) if notes else None
    if r is None or r.returncode not in (0, 1):       # 2-5: not run or not collected here, CI decides
        return note
    if r.returncode == 0:
        left = skipped(r.stdout or "")
        return ("NOTE: not checked on this computer, CI decides: " + "; ".join(notes + left)[:600]) if left else note
    out = (r.stdout or "") + (r.stderr or "")
    if only_here(out):                                # an import or path error is this computer's, not the change's
        return "NOTE: not checked on this computer, CI decides: " + _failure(out)[:300]
    return f"a test this change adds or edits fails on this computer: {_failure(out)}"
