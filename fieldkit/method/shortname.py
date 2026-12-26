"""A new fk short name is run through the message rules in the push, not first on main (G19.173).

    fieldkit ship preflight        gate `new-short-name` calls gate(root)

Pull request 3362 added `fk plan-close`; its output lists plan rows, the message check reads a row number as an internal
code, and main went red for 25 minutes. The cause: tests/testmap.yaml sent the sweep (tests/test_command_sweep_*.py) only
for fieldkit/aliases.py, never for fieldkit/desk/aliases.yaml where the names live, so CI skipped it on that change.
Here each name the branch adds to aliases.yaml runs once, from an empty home in a clone, and its output is judged by
the same rules as the sweep (tester_path.judge). A name listed in tester_skip.yaml is not run. At most MOST names.
"""
import sys
from pathlib import Path

from .. import proc as fkproc
from ..core.settings import load_yaml

ALIASES = "fieldkit/desk/aliases.yaml"
MOST = 5


def _names(text):
    data = load_yaml(text) or {}
    return set(data.get("aliases") or data) if isinstance(data, dict) else set()


def added(old, new):
    """-> the short names in NEW and not in OLD (both the text of aliases.yaml), sorted."""
    return sorted(_names(new) - _names(old))


def _git(root, *args, run=fkproc.run):
    r = run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} gave no answer: {(r.stderr or '').strip()[:200]}")
    return r.stdout or ""


def gate(root, base="main", run=fkproc.run, judge=None):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    from . import tester_path
    root = Path(root)
    ref = f"origin/{base}"
    try:
        if ALIASES not in _git(root, "diff", "--name-only", f"{ref}...HEAD", run=run).split():
            return None
        old = _git(root, "show", f"{ref}:{ALIASES}", run=run)
    except RuntimeError as e:
        return f"NOT CHECKED: {e}"
    new = (root / ALIASES).read_text(encoding="utf-8")
    skip = tester_path.skipped()
    todo = [n for n in added(old, new) if n not in skip][:MOST]
    if not todo:
        return None
    judge = judge or tester_path.judge
    with tester_path.own_copy(root) as copy:
        bad = [r for r in (judge("fk " + n, tester_path.idle_of(n), copy) for n in todo) if r["problems"]]
    if not bad:
        return None
    return ("a new short name leaves a message problem:\n" + tester_path.told(bad) +
            "\nA command whose own content is plan rows gets its line under content: in fieldkit/ui/message_rules.yaml; "
            "any other says the thing in plain words.")


def main(argv=None):
    f = gate(Path(argv[0]) if argv else Path("."))
    print(f"FAIL: {f}\nNEXT: fix the message, commit, push" if f else "PASS: no new short name leaves a problem\nNEXT: none")
    return 3 if f else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
