# Version: 1.1.0 · updated 26-12-21
"""`fieldkit task report --status done` is refused when the job's work is not on GitHub (plan G15.4; mistake
report.said-done-unpushed, 1,120 hook stops in two weeks).

Three plain questions, answered from git and GitHub, never from the worker's word:
  1. is the branch pushed (nothing local that origin lacks)?   2. is there a pull request?   3. is its CI red?
Pending CI is fine (auto-merge waits for it); merged is fine. A report with no branch claims no code and passes.
GitHub unreachable -> refused, and says NOT verified (fail closed); the next command retries. No model, no network
needed for question 1.
"""
import json
from .roles import ends as _ends

from fieldkit import proc as fkproc
from fieldkit import planrows

PUSH = "fieldkit ship push --auto"
NO_CODE = "No code changed? Send the same report without --branch"
_NONE = ("none", "-", "no", "n/a", "null")


def no_branch(name):
    """`--branch none` says there is no branch; it is not the name of one."""
    return "" if str(name or "").strip().lower() in _NONE else name


READ_PR = ("gh", "pr", "view")


def _gh_env(argv):
    """The environment for ONE read: `gh pr view` inside an autopilot run gets ship's login back; else None (inherit).
    An autopilot run hides gh's login (fieldkit/autopilot/run.py), so every job's `task report --status done` was
    refused as "NOT verified" although its PR had merged. Owner decision 2026-12-21 (inbox hardline "Let a finished
    job tell the harness it is finished", answered yes): the done check may read the pull request's state with the
    login ship already uses (fieldkit/method/ship.py ship_env, owner decision inbox #145). Only `gh pr view`, which
    reads; no other gh or git call gets it. ship's push markers are taken out: this is not a push."""
    import os
    if tuple(argv[:3]) != READ_PR or os.environ.get("FIELDKIT_AUTOPILOT") != "1":
        return None
    from fieldkit.method import ship
    env = ship.ship_env()
    env.pop("FIELDKIT_SHIP_PUSH", None)
    env.pop("FIELDKIT_SHIP_PYTHON", None)
    return env


def _run(argv, cwd=None):
    env = _gh_env(argv)
    kw = {"env": env} if env is not None else {}
    r = fkproc.run(argv, capture_output=True, text=True, timeout=60, cwd=cwd, **kw)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def refusal(branch, pr="", cwd=None, run=_run):
    """-> the sentence refusing `done` (what is missing + the next command), or ''."""
    if not branch:
        return ""
    rc, ahead, _ = run(["git", "rev-list", "--count", f"origin/{branch}..{branch}"], cwd)
    if rc != 0:                                    # no origin/BRANCH at all: never pushed
        rc2, _, _ = run(["git", "rev-parse", "--verify", "-q", branch], cwd)
        if rc2 == 0:
            return f"branch {branch} was never pushed, so the work exists on this computer only. Next: {PUSH}"
        rc3, _, _ = run(["git", "rev-parse", "--verify", "-q", f"origin/{branch}"], cwd)
        if rc3 != 0:
            return (f"branch {branch} exists neither here nor on GitHub: check the name given to --branch "
                    f"(`git branch --show-current` prints it). {NO_CODE}")
    elif ahead.strip() not in ("", "0"):
        return f"branch {branch} has {ahead.strip()} commit(s) not on GitHub. Next: {PUSH}"
    rc, out, err = run(["gh", "pr", "view", pr or branch, "--json", "state,statusCheckRollup,url"], cwd)
    if rc != 0:
        if "no pull requests found" in err or "Could not resolve" in err:
            return f"branch {branch} has no pull request. Next: {PUSH}. {NO_CODE}"
        return (f"NOT verified: GitHub could not be read ({_ends(err) or 'no answer'}). "
                "Next: run the same report again when `gh auth status` is fine")
    try:
        d = json.loads(out)
    except ValueError:
        return "NOT verified: GitHub gave an unreadable answer. Next: run the same report again"
    if d.get("state") == "MERGED":
        return ""
    if d.get("state") == "CLOSED":
        return f"the pull request {d.get('url', '')} is closed, not merged. Next: {PUSH}"
    red = [c.get("name") or c.get("context") or "?" for c in d.get("statusCheckRollup") or []
           if (c.get("conclusion") or c.get("state") or "").upper() in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED")]
    if red:
        return (f"the pull request {d.get('url', '')} is red: {', '.join(red[:4])}. "
                f"Next: fieldkit ship ci-wait {pr or branch} (it shows the failing log)")
    return ""


def open_row_refusal(task, branch="", pr="", note="", repo=None, main_text=None):
    """-> why a plan-row job with neither branch nor pull request may not say done, or ''. 2026-12-14..20: G14.101 was
    reported done 59 times with no pull request while the plan still called it open, so it was started again (93 jobs).
    Done means the plan agrees: the row is closed on main, or this job's own pull request closes it. In a job with
    several rows only a row the note calls done has to be closed: one it calls blocked is reported as open."""
    if branch or pr:
        return ""
    from pathlib import Path

    from . import batchrows, slotfill
    repo = Path(repo or Path(__file__).resolve().parents[2])
    read = main_text or slotfill.git_main_text
    still = []
    rows = slotfill._row_ids_of_brief((task or {}).get("brief"))
    said = batchrows.outcomes(note) if len(rows) > 1 else {}
    for rid in rows:
        if said.get(rid, ("done", ""))[0] != "done":
            continue
        text = read(repo, planrows.path_of(rid, repo))          # docs/plan/rows, else docs/plan/done (G19.166)
        if text and slotfill.startable([slotfill.row_of_text(rid, text)]):
            still.append(rid)
    if not still:
        return ""
    return (f"the plan on main still calls {', '.join(still)} open and this report has no pull request. Nothing left to do? "
            f"Set `state: DONE: COMMIT that did it` in docs/plan/rows/{still[0]}.md and push it: {PUSH}. Something is "
            "missing? Report --status blocked --note \"what is missing\"")


# ---- G15.4 #5: the done report names old open plan rows the change touched (mistake fix.old-rows-forgotten) ----
AGE_DAYS = 7
_GENERIC = {"test", "tests", "init", "main", "utils", "config", "readme", "setup", "conftest", "index", "common"}


def _stems(changed):
    """File names (no folder, no extension) of the change, long enough to be a real word: the row text is searched for them."""
    out = set()
    for f in changed:
        stem = str(f).replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
        stem = stem[5:] if stem.startswith("test_") else stem
        if len(stem) >= 5 and stem not in _GENERIC:
            out.add(stem)
    return out


def _first_seen(path, run=_run, cwd=None):
    rc, out, _ = run(["git", "log", "--diff-filter=A", "--format=%at", "--", str(path)], cwd)
    ts = [int(x) for x in out.split() if x.isdigit()] if rc == 0 else []
    return min(ts) if ts else None


def old_rows(changed, rows_dir="docs/plan/rows",          # planrows.OPEN: only unfinished rows can be old
             now=None, age_days=AGE_DAYS, first_seen=_first_seen, cwd=None):
    """-> [(row id, age in days, first line)] of rows still open (not DONE/DROPPED/OWNER/HELD/PARKED...) whose file is
    older than age_days and whose text names a file this change touched. Oldest first. Reads files and git only."""
    import time
    from pathlib import Path

    from .slotfill import file_rows, startable
    stems = _stems(changed)
    if not stems:
        return []
    now = now or time.time()
    out = []
    for r in startable(file_rows(rows_dir)):
        f = Path(rows_dir) / f"{r['row']}.md"
        try:
            text = f.read_text(encoding="utf-8").lower()
        except OSError:
            continue
        if not any(s in text for s in stems):     # the cheap text test first: most rows end here, no git program
            continue
        born = first_seen(f)
        if born is None or (now - born) / 86400 < age_days:
            continue
        out.append((r["row"], int((now - born) // 86400), (r.get("what") or "")[:90]))
    return sorted(out, key=lambda x: -x[1])


def old_rows_lines(branch, cwd=None, **kw):
    """-> the lines the done report prints ([] when none): each old open row the branch touched, then the next command."""
    if not branch:
        return []
    rc, out, _ = _run(["git", "diff", "--name-only", f"origin/main...{branch}"], cwd)
    changed = out.split() if rc == 0 else []
    rows = old_rows(changed, cwd=cwd, **kw)
    if not rows:
        return []
    return ([f"OLD PLAN ROWS this change touched, open more than {AGE_DAYS} days ({len(rows)}):"]
            + [f"  {rid}  {age} days  {what}" for rid, age, what in rows]
            + ["NEXT: fk master   (close each row this change finishes, or say in its file why it stays open)"])
