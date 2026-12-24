"""A repair, in any project, leaves its lesson where the next one is found (G17.117, owner 2026-12-24).

    fieldkit ship preflight        gate `repair-lesson`, in every repository (shippreflight.EVERY_REPO)

A branch named fix/... is asked for one of these before its first push:
  - in Fieldkit: a line added to the don't list, a cookbook or the failure signatures;
  - anywhere: a commit line `Lesson: ID` that names a don't rule or a shared cookbook step that exists here;
  - anywhere: `Lesson: ID URL`, where URL is the Fieldkit request that adds the new rule.
A branch that is already on GitHub is not asked again, so a sent request is never held.
"""
import re
from pathlib import Path

from .. import proc as fkproc

HOME = Path(__file__).resolve().parents[1]
RULES = HOME / "method" / "dont.yaml"
STEPS = HOME / "cookbook" / "shared.yaml"
PREFIX = "fix/"
PLACES = re.compile(r"^(fieldkit/method/dont\.yaml|fieldkit/cookbook/shared\.yaml|projects/[^/]+/cookbook\.yaml|"
                    r"fieldkit/build/signatures/[^/]+\.yaml)$")
LINE = re.compile(r"^Lesson:[ \t]*(\S+)(?:[ \t]+(\S+))?[ \t]*$", re.M)
REQUEST = re.compile(r"^https://github\.com/[\w.-]+/Gorilla\.Fieldkit/pull/\d+$")


def known():
    """-> the ids a `Lesson:` line may name: every don't rule and every shared cookbook step."""
    rules = re.findall(r"^\s*- id: (\S+)", RULES.read_text(encoding="utf-8"), re.M)
    steps = re.findall(r"^  ([\w-]+/[\w-]+):\s*$", STEPS.read_text(encoding="utf-8"), re.M)
    return set(rules) | set(steps)


def adds_a_lesson(numstat):
    """-> True when the branch adds a line to a place where lessons live. numstat: `ADDED<tab>REMOVED<tab>PATH`."""
    rows = [r.split("\t") for r in numstat.splitlines()]
    return any(len(r) == 3 and r[0] not in ("0", "-") and PLACES.match(r[2]) for r in rows)


def finding(branch, messages, numstat, ids):
    """-> None (fine) or what is missing."""
    if not branch.startswith(PREFIX) or adds_a_lesson(numstat):
        return None
    named = LINE.findall("\n".join(messages))
    if any(i in ids or REQUEST.match(url) for i, url in named):
        return None
    if named:
        return f"the commit line names the lesson {named[0][0]!r}, and no don't rule or shared step has that id"
    return f"branch {branch} is a repair and says nowhere how the fault is avoided next time"


def _git(root, *args, run):
    r = run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return (r.stdout or "").strip() if r.returncode == 0 else None


def gate(root, run=fkproc.run):
    """Preflight gate: -> None (pass) or the finding."""
    branch = _git(root, "branch", "--show-current", run=run) or ""
    if not branch.startswith(PREFIX) or _git(root, "rev-parse", "--verify", f"refs/remotes/origin/{branch}", run=run):
        return None
    base = next((b for b in ("origin/main", "origin/HEAD") if _git(root, "rev-parse", "--verify", b, run=run)), None)
    if base is None:
        return None                                  # nothing on GitHub to compare with: the first push of a repository
    log = _git(root, "log", "--no-merges", f"{base}..HEAD", "--format=%B%x00", run=run)
    stat = _git(root, "diff", "--numstat", f"{base}...HEAD", run=run)
    if log is None or stat is None:
        return "git gave no answer, so this branch was not checked for its lesson"
    return finding(branch, log.split("\x00"), stat, known())
