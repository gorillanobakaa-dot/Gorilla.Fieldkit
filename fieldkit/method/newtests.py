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
    named = [x for x in rows if x.startswith("FAILED ")][:3]
    why = next((x for x in rows if x.startswith("E ")), "")
    return "; ".join(named + ([why] if why else [])) or (rows[-1] if rows else "it failed")


def skipped_line(text: str) -> str:
    """One line naming the tests that were skipped here (no console in a hidden job, no pytest plugin): '' when none."""
    names = [x.split("]", 1)[-1].strip() for x in text.splitlines() if x.startswith("SKIPPED [")]
    return f"new-tests: {len(names)} skipped here, CI decides: " + "; ".join(n[:90] for n in names[:3]) if names else ""


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: None (pass, or nothing this computer can judge) or the test that failed here."""
    import importlib.util
    ids = chosen(root, base, run)
    if not ids or importlib.util.find_spec("pytest") is None:
        return None
    try:
        r = run([sys.executable, "-m", "pytest", "-q", "-x", "-rfEs", "-p", "no:cacheprovider", *ids], cwd=str(root),
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=LIMIT_S,
                stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, OSError):
        return None                                   # slow is not wrong: CI decides
    if skipped := skipped_line((r.stdout or "")):
        print(skipped, file=sys.stderr)               # G19.162: said once, never a refusal
    if r.returncode != 1:                             # 0 passed; 2-5: not run or not collected here, CI decides
        return None
    return f"a test this change adds or edits fails on this computer: {_failure((r.stdout or '') + (r.stderr or ''))}"
