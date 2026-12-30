"""A merge of main into a branch loses no test (G19.544, 2026-12-30).

2026-12-24: joining main into a branch dropped a test another job had added an hour before; git saw no conflict and a
missing test never fails. The gate `weaken` counts removed against added tests, so a branch that also adds one hid it.
This one reads names. For each merge commit the branch made it compares both parents with the result: a test one side had
and the result has not is lost, unless the other side took it out in a commit of its own. A test that is back at HEAD, or
a commit line `Weakens-tests: WHY`, passes.

2026-12-30: a repair job took three proof rows about other causes out of a list (tests/*mutations*.yaml) and nothing said so:
a rule with no proof row is a rule whose test may stop holding it. `lost_rows` names each row that went while the text it
swaps still stands in its file.
"""
import re

from pathlib import Path

from .. import proc as fkproc
from ..core.settings import load_yaml
from .weaken import reason

NAME = re.compile(r"^([+-])\s*(?:async\s+)?def\s+(test_\w+)\s*\(", re.M)


def _git(root, *args, run=fkproc.run):
    r = run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(f"git {args[0]}: {(r.stderr or '').strip()[:200]}")
    return r.stdout


def gone(root, old, new, run=fkproc.run):
    """-> test names the change old -> new takes out and puts nowhere else (a moved test is not gone)."""
    seen = {"+": set(), "-": set()}
    for sign, name in NAME.findall(_git(root, "diff", "-U0", "-G", r"def +test_", old, new, "--", "tests", run=run)):
        seen[sign].add(name)
    return seen["-"] - seen["+"]


def lost(root, ref, run=fkproc.run):
    """-> {test name: merge commit} for the merges on ref..HEAD."""
    out = {}
    for line in _git(root, "log", "--merges", "--format=%H %P", f"{ref}..HEAD", run=run).splitlines():
        merge, *sides = line.split()
        if len(sides) != 2:
            continue
        for side, other in (sides, sides[::-1]):
            names = gone(root, side, merge, run=run)
            if names:                                    # the base is asked only for a merge that dropped a name
                base = _git(root, "merge-base", side, other, run=run).strip()
                out.update(dict.fromkeys(names - gone(root, base, other, run=run), merge))
    return {n: m for n, m in out.items() if n in gone(root, m + "^1", "HEAD", run=run) | gone(root, m + "^2", "HEAD", run=run)}


def _rows(text):
    """-> {(file, text to swap)} of one proof list."""
    rows = load_yaml(text) or []
    return {(str(r["file"]), str(r["swap"][0])) for r in rows if isinstance(r, dict) and r.get("file") and r.get("swap")}


def _still_there(root, file, text):
    p = Path(root) / file
    return p.is_file() and p.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n").count(text) == 1


def lost_rows(root, ref, run=fkproc.run):
    """-> [(file, text)] of the proof rows this branch took out of every list it touches while their text still stands."""
    base = _git(root, "merge-base", ref, "HEAD", run=run).strip()
    old, new = set(), set()
    for line in _git(root, "diff", "--name-status", "--no-renames", base, "HEAD", "--", "tests/*mutations*.yaml", run=run).splitlines():
        kind, name = line.split("\t")
        old |= set() if kind == "A" else _rows(_git(root, "show", f"{base}:{name}", run=run))
        new |= set() if kind == "D" else _rows(_git(root, "show", f"HEAD:{name}", run=run))
    return sorted(r for r in old - new if _still_there(root, *r))


def _words(found, rows):
    """-> the finding, one sentence for each kind; "" when nothing was lost."""
    out = []
    if found:
        what = "; ".join(f"{n} (merge {m[:10]})" for n, m in sorted(found.items())[:5])
        out.append(f"{len(found)} test(s) were lost in a merge that showed no conflict: {what}.")
    if rows:
        what = "; ".join(f"{f}: {t.strip()[:60]!r}" for f, t in rows[:5])
        out.append(f"{len(rows)} proof row(s) were taken out of tests/*mutations*.yaml while the text they swap still stands: {what}.")
    return " ".join(out)


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    ref = f"origin/{base}"
    said = _words(lost(root, ref, run=run), lost_rows(root, ref, run=run))
    if not said or reason(_git(root, "log", f"{ref}..HEAD", "--format=%B%x00", run=run).split("\x00")):
        return None
    return said + " Put each one back and commit; if it is meant, add a commit line `Weakens-tests: WHY`"
