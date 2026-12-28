"""The push gate of the files only the owner changes (autopilot hard line 3): the guards that stop an agent.

The hook refuses a model's edit of these files only where it can read it. 2026-12-24: a job wrote budget.py through a
Python script and committed it with `git add -A && git commit`; when the hook looked, nothing was staged yet. This gate
reads the commits themselves, so the way the change was typed does not matter. The owner's yes is an approved inbox item
that names the file, cited in a commit message: `Owner-approved: inbox 657`."""
import re

from .. import proc as fkproc
from ..autopilot import inbox
from ..autopilot.hardlines import ENFORCING

CITED = re.compile(r"^Owner-approved: inbox (\d+)\s*$", re.M)
OWNER_LISTS = ("fieldkit/method/codegate_proven.yaml",)    # data that lets code past a check: the owner's yes, by name


def approved_text(numbers):
    """Everything the owner read and approved in the inbox items with these numbers, as one text."""
    return "\n".join(str(it) for it in inbox.items(None) if it.get("n") in numbers and it.get("approved") is True)


def _guarded(f):
    return bool(ENFORCING.fullmatch(f)) or f in OWNER_LISTS


def finding(files, messages, text_of=approved_text):
    """-> None, or the line that names every owner-only file no approved item names."""
    mine = [f for f in files if ENFORCING.fullmatch(f) or f in OWNER_LISTS]
    if not mine:
        return None
    text = text_of({int(n) for n in CITED.findall(messages)})
    bare = [f for f in mine if f not in text]
    return f"only the owner changes {', '.join(bare)}; no approved inbox item names it" if bare else None


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    out = []
    for args in (["diff", "--name-only", f"origin/{base}...HEAD"], ["log", f"origin/{base}..HEAD", "--format=%B"]):
        r = run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            return f"the changed files could not be read: git {args[0]} said {(r.stderr or '').strip()[:200]}"
        out.append(r.stdout or "")
    files, messages = out[0].splitlines(), out[1]
    found = finding(files, messages)
    mine = [f for f in files if _guarded(f)]
    if mine and not found:
        items = ", ".join(sorted(set(CITED.findall(messages))))
        print(f"NOTE owner-files: {', '.join(mine)} has the owner's yes (inbox {items}); the merge train takes it.")
    return found
