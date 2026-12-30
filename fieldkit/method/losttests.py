"""A merge of main into a branch loses no test (G19.544, 2026-12-30).

2026-12-24: joining main into a branch dropped a test another job had added an hour before; git saw no conflict and a
missing test never fails. The gate `weaken` counts removed against added tests, so a branch that also adds one hid it.
This one reads names. For each merge commit the branch made it compares both parents with the result: a test one side had
and the result has not is lost, unless the other side took it out in a commit of its own. A test that is back at HEAD, or
a commit line `Weakens-tests: WHY`, passes.
"""
import re

from .. import proc as fkproc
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


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    ref = f"origin/{base}"
    found = lost(root, ref, run=run)
    if not found or reason(_git(root, "log", f"{ref}..HEAD", "--format=%B%x00", run=run).split("\x00")):
        return None
    what = "; ".join(f"{n} (merge {m[:10]})" for n, m in sorted(found.items())[:5])
    return (f"{len(found)} test(s) were lost in a merge that showed no conflict: {what}. Put each one back and commit; if it "
            "is meant, add a commit line `Weakens-tests: WHY`")
