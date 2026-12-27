"""`fk why-held RUN-or-PR`: why does a job on GitHub not end, and when does it end by itself? (row G19.230)

Found 2026-12-27: `shard (windows-latest, 6)` ran 89 minutes while its siblings took 2 to 14, and nothing said why;
GitHub gives no log of a running job. This reads only (`gh api`), never cancels, never re-runs, has no model in it.

    fieldkit gh why RUN-or-PR [--repo FOLDER-or-OWNER/NAME] [--json]

One line per unfinished job, one verdict:
    WAITING  queued; the machines of this run and the account's working limit (fieldkit/github/limits.yaml)
    RUNNING  younger than 3 x its slowest finished sibling (and inside the step budget)
    HELD     older than that, past the step budget, or a check annotation of the job says "held"
    GONE     the run or the job no longer exists
A held job prints the annotation words, the step, the age, the siblings' times, the bound passed and the clock time at
which the job ends by itself (its step's start + FIELDKIT_STEP_BUDGET_S of .github/workflows/tests.yml; the idle and
per-test bounds come from .github/ci.yaml `hang`). Exit 0 nothing held, 3 something HELD, 1 not read, 2 bad usage.
LONG HORIZON: time is only a reason to LOOK; the command never ends a job.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from fieldkit.core.settings import load_yaml
from fieldkit.github import ghact, ghcore, limits
from fieldkit.github.ghcore import Stop

FACTOR = 3                      # RUNNING until a job is older than this many times its slowest finished sibling
MAX_ANNOTATED = 4               # annotations are read for at most this many running jobs of one run
BIG = 1_000_000                 # a number above this is a run id; below it a pull request number
STEP_BUDGET = re.compile(r"FIELDKIT_STEP_BUDGET_S:\s*[\"']?(\d+)")


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _clock(t):
    return time.strftime("%H:%M", time.localtime(t))


def _min(sec):
    return f"{round(sec / 60)} min"


def bounds(root):
    """-> {'step_s','idle_s','test_s'} from the checkout's own files; a missing value is None (never a made-up one)."""
    root, out = Path(root), {"step_s": None, "idle_s": None, "test_s": None}
    try:
        hang = (load_yaml((root / ".github" / "ci.yaml").read_text(encoding="utf-8")) or {}).get("hang") or {}
        out["idle_s"] = int(hang["idle"]) if hang.get("idle") else None
        out["test_s"] = int(hang["test_minutes"]) * 60 if hang.get("test_minutes") else None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        m = STEP_BUDGET.search((root / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
        out["step_s"] = int(m.group(1)) if m else None
    except OSError:
        pass
    return out


def _step(job):
    """-> (name, started epoch) of the step that runs now, else the newest started one."""
    steps = [s for s in job.get("steps") or [] if s.get("started_at")]
    live = [s for s in steps if s.get("status") == "in_progress"] or steps[-1:]
    return (live[-1].get("name"), _ts(live[-1]["started_at"])) if live else (None, None)


def _base(name):
    return re.sub(r"\s*\(.*\)\s*$", "", name or "")


def siblings(job, jobs):
    """-> seconds each finished job of the same matrix took."""
    out = []
    for j in jobs:
        if j is job or j.get("status") != "completed" or _base(j.get("name")) != _base(job.get("name")):
            continue
        a, b = _ts(j.get("started_at")), _ts(j.get("completed_at"))
        if a and b and b >= a:
            out.append(b - a)
    return out


def held_words(notes):
    """-> the title and message of the first annotation that says the job is held, else ''."""
    for n in notes or []:
        text = f"{n.get('title') or ''}: {n.get('message') or ''}".strip(": ")
        if re.search(r"\bheld\b", text, re.I):
            return text[:300]
    return ""


def _reasons(age, sib, step_age, b):
    """-> the bounds this job has passed, as words."""
    out = []
    if sib and age > FACTOR * max(sib):
        out.append(f"{FACTOR} x its slowest finished sibling ({_min(FACTOR * max(sib))})")
    if b.get("step_s") and step_age is not None and step_age > b["step_s"]:
        out.append(f"the step budget ({_min(b['step_s'])})")
    return out


def judge(job, jobs, notes, b, now, busy=0):
    """One unfinished job -> {'verdict', 'line', ...}. No network: everything it needs is handed in."""
    name = job.get("name") or "?"
    if job.get("status") in ("queued", "waiting", "pending"):
        return _waiting(name, busy)
    started = _ts(job.get("started_at")) or now
    age = max(0, now - started)
    step, step_at = _step(job)
    step_age = max(0, now - step_at) if step_at else None
    sib = siblings(job, jobs)
    passed = _reasons(age, sib, step_age, b)
    said = held_words(notes)
    res = {"job": name, "step": step, "age_s": round(age), "siblings_s": [round(x) for x in sorted(sib)],
           "annotation": said, "passed": passed}
    res["ends_at"] = step_at + b["step_s"] if b.get("step_s") and step_at else None
    res["verdict"] = "HELD" if (said or passed) else "RUNNING"
    res["line"] = _line(res, sib, b)
    return res


def _waiting(name, busy):
    w = limits.working().get("total")
    return {"verdict": "WAITING", "job": name,
            "line": f"WAITING {name}: queued; {busy} job(s) of this run run now" + (f", the account works up to {w} at once" if w else "")}


def _line(r, sib, b):
    head = f"{r['verdict']} {r['job']}: " + (f"step \"{r['step']}\" " if r["step"] else "") + f"{_min(r['age_s'])} old"
    if sib:
        head += f"; finished siblings took {_min(min(sib))}" + (f" to {_min(max(sib))}" if _min(max(sib)) != _min(min(sib)) else "")
    if r["verdict"] == "RUNNING":
        return head + (f"; ends by itself by {_clock(r['ends_at'])}" if r["ends_at"] else "")
    head += (f"; GitHub shows: {r['annotation']}" if r["annotation"] else "")
    head += ("; passed " + " and ".join(r["passed"]) if r["passed"] else "")
    return head + _ends(r["ends_at"], b)


def _ends(ends_at, b):
    if not ends_at:
        return ""
    late = "ended by now if its own programs obey" if ends_at < time.time() else "ends by itself"
    return f"; {late} at {_clock(ends_at)} (step budget {_min(b['step_s'])}; no test runs over {_min(b['test_s'] or 0)})"


# ---- reading GitHub ------------------------------------------------------------------------------------------------
def _slug(repo):
    p = Path(str(repo))
    if p.exists():
        slug = ghact.default_repo() if str(repo) == "." else None
        if slug is None:
            from fieldkit.core import sync
            slug = sync._slug(str(p))
        return slug, p
    return str(repo), Path(".")


def run_ids(gh, slug, arg):
    """-> the unfinished run ids of a run id or a pull request number."""
    n = int(arg)
    if n > BIG:
        return [n]
    pr = ghact.pr_facts(gh, slug, n)
    d, why = gh.json("api", f"repos/{slug}/actions/runs?head_sha={pr['head']}&per_page=30")
    if d is None:
        raise Stop(f"NOT CHECKED: the runs of pull request #{n} could not be read: {(why or '').strip()[:120]}")
    return [r["id"] for r in d.get("workflow_runs") or [] if r.get("status") != "completed"]


def read_jobs(gh, slug, rid):
    """-> jobs, or None when the run is gone (HTTP 404). Raises Stop when GitHub could not be read."""
    d, why = gh.json("api", f"repos/{slug}/actions/runs/{rid}/jobs?per_page=100&filter=latest")
    if d is None:
        if "404" in str(why):
            return None
        raise Stop(f"NOT CHECKED: gh api actions/runs/{rid}/jobs said: {(why or 'no answer').strip()[:150]}")
    jobs = d.get("jobs") or []
    return (ghcore.run_jobs(gh, slug, rid) or jobs) if len(jobs) >= 100 else jobs


def read_notes(gh, slug, job):
    d, _why = gh.json("api", f"repos/{slug}/check-runs/{job['id']}/annotations")
    return d if isinstance(d, list) else []


def why(arg, repo=".", gh=None, now=None):
    """-> {'repo','runs':[{'run','state','jobs':[verdicts]}],'held':n}. Raises Stop('NOT CHECKED ...')."""
    gh, now = gh or ghcore.reader(), now or time.time()
    slug, root = _slug(repo)
    if not slug:
        raise Stop("Name the repository: --repo OWNER/NAME (this folder is not a GitHub checkout).", 2)
    b, runs = bounds(root), []
    for rid in run_ids(gh, slug, arg):
        jobs = read_jobs(gh, slug, rid)
        if jobs is None:
            runs.append({"run": rid, "state": "GONE", "jobs": [{"verdict": "GONE", "line": f"GONE run {rid}: GitHub no longer has it"}]})
            continue
        runs.append({"run": rid, "state": "read", "jobs": _verdicts(gh, slug, jobs, b, now)})
    held = sum(1 for r in runs for j in r["jobs"] if j["verdict"] == "HELD")
    return {"repo": slug, "bounds": b, "runs": runs, "held": held}


def _verdicts(gh, slug, jobs, b, now):
    open_jobs = [j for j in jobs if j.get("status") != "completed"]
    running = [j for j in open_jobs if j.get("status") == "in_progress"]
    out = []
    for j in open_jobs:
        notes = read_notes(gh, slug, j) if j in running[:MAX_ANNOTATED] else []
        out.append(judge(j, jobs, notes, b, now, busy=len(running)))
    return out


def _unsaid(verdicts, rid, seen):
    out = []
    for v in verdicts:
        if v["verdict"] == "HELD" and (rid, v.get("job")) not in seen:
            seen.add((rid, v.get("job")))
            out.append(v["line"])
    return out


def held_lines(gh, slug, head, seen, root=".", now=None):
    """The wait's one call (ship ci-wait, the train): the HELD lines of the unfinished runs of `head` not said before.
    `seen` is the set of job names already said. Never raises: a wait must not fail on a look."""
    try:
        d, _w = gh.json("api", f"repos/{slug}/actions/runs?head_sha={head}&per_page=30")
        b, now, out = bounds(root), now or time.time(), []
        for r in (d or {}).get("workflow_runs") or []:
            if r.get("status") != "completed":
                out += _unsaid(_verdicts(gh, slug, read_jobs(gh, slug, r["id"]) or [], b, now), r["id"], seen)
        return out
    except Exception:          # noqa: BLE001 - a look at a held job never ends the wait that asked
        return []


def render(res):
    lines = [f"{res['repo']}"]
    for r in res["runs"]:
        lines += [f"run {r['run']}:"] if len(res["runs"]) > 1 else []
        lines += [j["line"] for j in r["jobs"]] or [f"run {r['run']}: no unfinished job"]
    if not any(r["jobs"] for r in res["runs"]):
        lines.append("nothing unfinished: every job of the run has ended")
    return "\n".join(lines)


def next_step(res):
    if res["held"]:
        return "do not cancel on time alone: read the GitHub error above, wait for the time it gives, then fk gh log RUN"
    return "nothing is held: wait (fk ci), or look elsewhere with fk gh"


def _usage(asked):
    print(__doc__.split("\n\n")[0] + "\nUsage: fieldkit gh why RUN-or-PR [--repo FOLDER] [--json]")
    print("NEXT: fk why-held 12345 --repo .")
    return 0 if asked else 2


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit gh why", add_help=False)
    ap.add_argument("target", nargs="?")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a, rest = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    if a.help or rest or not (a.target or "").isdigit():
        return _usage(a.help)
    try:
        res = why(a.target, a.repo)
    except Stop as e:
        print(e.text)
        print("NEXT: fk gh limits   (is gh logged in? gh auth status)")
        return e.code
    print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else render(res))
    if not a.json:
        print("NEXT: " + next_step(res))
    return 3 if res["held"] else 0
