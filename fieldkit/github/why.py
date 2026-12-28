"""`fk why-held RUN-or-PR`: why does a job on GitHub not end, and when does it end by itself? (row G19.230)

Found 2026-12-27: `shard (windows-latest, 6)` ran 89 minutes while its siblings took 2 to 14, and nothing said why;
GitHub gives no log of a running job. This reads only (`gh api`), never cancels, never re-runs, has no model in it.

    fieldkit gh why RUN-or-PR [--repo FOLDER-or-OWNER/NAME] [--json]

One line per unfinished job, one verdict:
    WAITING  queued; the machines of this run and the account's working limit (fieldkit/github/limits.yaml)
    RUNNING  younger than 3 x its slowest finished sibling (same matrix, same system) and inside its own limits
    HELD     older than that, past a limit of its own, or a check annotation of the job says "held"
    GONE     the run or the job no longer exists
A held job prints the annotation words, the step, the age, the siblings' times, the bound passed and the clock time at
which the job ends by itself. That time comes from the job's OWN entry in the workflow file of this checkout: the
FIELDKIT_STEP_BUDGET_S of the step that runs, else the job's `timeout-minutes`; no sure match = "end time not known".
Annotations that could not be read are said in the job's line, never taken for "none".
Exit 0 nothing held, 3 something HELD, 1 not read (also: only the annotations), 2 bad usage.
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
FLOOR_S = 1800                  # the sibling bound is never under this: early in a run the slowest finished sibling is quick (runs 52104773114, 52104661944)
NODES = 100                     # GitHub answers for at most this many nodes in one GraphQL query
BIG = 1_000_000                 # a number above this is a run id; below it a pull request number
WORKFLOW_NAME = re.compile(r"^name:\s*(.+?)\s*(?:#.*)?$", re.M)
EXPRESSION = re.compile(r"\$\{\{.*?\}\}")
SYSTEM = re.compile(r"windows|ubuntu|macos", re.I)
NO_WORK = ("skipped", "cancelled")          # such a sibling's time says nothing about the work
ANNOTATIONS = ("query{nodes(ids:%s){... on CheckRun{id annotations(first:100)"
               "{pageInfo{hasNextPage} nodes{title message}}}}}")


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _clock(t):
    return time.strftime("%H:%M", time.localtime(t))


def _min(sec):
    return f"{round(sec / 60)} min"


def _yaml(text):
    """-> the mapping of a YAML text, {} when it is none."""
    import yaml
    try:
        d = load_yaml(text)
    except yaml.YAMLError:
        return {}
    return d if isinstance(d, dict) else {}


def bounds(root):
    """-> {'idle_s','test_s'} of the checkout's ci.yaml; a missing value is None (never a made-up one). root None =
    another repository: this checkout says nothing about it."""
    out = {"idle_s": None, "test_s": None}
    if root is None:
        return out
    try:
        hang = _yaml((Path(root) / ".github" / "ci.yaml").read_text(encoding="utf-8")).get("hang") or {}
        out["idle_s"] = int(hang["idle"]) if hang.get("idle") else None
        out["test_s"] = int(hang["test_minutes"]) * 60 if hang.get("test_minutes") else None
    except (OSError, ValueError, TypeError):
        pass
    return out


def own_jobs(root, workflow):
    """-> the `jobs` of the ONE workflow file of the checkout with this name; {} when none or several have it."""
    if root is None or not workflow:
        return {}
    found = []
    for f in sorted((Path(root) / ".github" / "workflows").glob("*.y*ml")):
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        m = WORKFLOW_NAME.search(text)
        if m and m.group(1).strip("'\"") == workflow:
            found.append(_yaml(text).get("jobs") or {})
    return found[0] if len(found) == 1 else {}


def _named(key, spec, name):
    """Is `name` (as GitHub shows it) a job of this entry of a workflow file?"""
    shown = str(spec.get("name") or key)
    want = ".+".join(re.escape(x) for x in EXPRESSION.split(shown))
    if "${{" not in shown and (spec.get("strategy") or {}).get("matrix"):
        want += r"(?: \(.+\))?"                 # GitHub adds the matrix values itself
    return re.fullmatch(want, name or "") is not None


def own_bounds(job, defs):
    """-> {'step_s','job_s'}: the budget of the step that runs and the job's timeout-minutes, from the one entry of
    the workflow file that fits this job. No sure match, or a value that is an expression: None."""
    fits = [d for k, d in defs.items() if isinstance(d, dict) and _named(k, d, job.get("name"))]
    if len(fits) != 1:
        return {"step_s": None, "job_s": None}
    limit = fits[0].get("timeout-minutes")
    return {"step_s": _step_budget(job, fits[0]), "job_s": limit * 60 if isinstance(limit, int) else None}


def _step_budget(job, entry):
    """-> the FIELDKIT_STEP_BUDGET_S of the step that runs now, as seconds, or None."""
    step, _at = _step(job)
    budgets = [str((s.get("env") or {}).get("FIELDKIT_STEP_BUDGET_S") or "") for s in entry.get("steps") or []
               if step and s.get("name") == step]
    return int(budgets[0]) if len(budgets) == 1 and budgets[0].isdigit() else None


def _step(job):
    """-> (name, started epoch) of the step that runs now, else the newest started one."""
    steps = [s for s in job.get("steps") or [] if s.get("started_at")]
    live = [s for s in steps if s.get("status") == "in_progress"] or steps[-1:]
    return (live[-1].get("name"), _ts(live[-1]["started_at"])) if live else (None, None)


def _matrix(job):
    """-> what jobs of one matrix share: the name before the brackets, the system named in them, the machine."""
    name = job.get("name") or ""
    base, _, inside = name.partition(" (")
    return base, tuple(x.lower() for x in SYSTEM.findall(inside)), tuple(job.get("labels") or ())


def siblings(job, jobs):
    """-> seconds each finished job of the same matrix took; a skipped or cancelled one did not do the work."""
    out = []
    for j in jobs:
        if j is job or j.get("status") != "completed" or j.get("conclusion") in NO_WORK or _matrix(j) != _matrix(job):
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
    bound = max(FACTOR * max(sib), FLOOR_S) if sib else 0
    if sib and age > bound:
        out.append(f"{FACTOR} x its slowest finished sibling ({_min(bound)})")
    if b.get("step_s") and step_age is not None and step_age > b["step_s"]:
        out.append(f"the step budget ({_min(b['step_s'])})")
    if b.get("job_s") and age > b["job_s"]:
        out.append(f"its own time limit ({_min(b['job_s'])})")
    return out


def _end(started, step_at, b):
    """-> (epoch, which limit) of the first limit of the job that ends it by itself, (None, '') when none is known."""
    ends = []
    if b.get("step_s") and step_at:
        ends.append((step_at + b["step_s"], f"step budget {_min(b['step_s'])}"
                     + (f"; no test runs over {_min(b['test_s'])}" if b.get("test_s") else "")))
    if b.get("job_s") and started:
        ends.append((started + b["job_s"], f"the job's own time limit {_min(b['job_s'])}"))
    return min(ends, default=(None, ""))


def judge(job, jobs, notes, b, now, busy=0):
    """One unfinished job -> {'verdict', 'line', ...}. No network: everything it needs is handed in. `notes` is the
    list of its annotations, or the words (str) of the read that failed."""
    name = job.get("name") or "?"
    if job.get("status") in ("queued", "waiting", "pending"):
        return _waiting(name, busy)
    started = _ts(job.get("started_at"))
    age = _since(started, now) or 0
    step, step_at = _step(job)
    sib = siblings(job, jobs)
    passed = _reasons(age, sib, _since(step_at, now), b)
    unread = notes if isinstance(notes, str) else ""
    said = "" if unread else held_words(notes)
    res = {"job": name, "step": step, "age_s": round(age), "siblings_s": [round(x) for x in sorted(sib)],
           "annotation": said, "annotations_not_read": unread, "passed": passed}
    res["ends_at"], limit = _end(started, step_at, b)
    res["verdict"] = "HELD" if (said or passed) else "RUNNING"
    res["line"] = _line(res, sib) + _ends(res, limit, now) + _unread_words(unread)
    return res


def _since(t, now):
    """-> seconds from t to now (never below 0), None when t is not known."""
    return max(0, now - t) if t else None


def _unread_words(unread):
    return f"; annotations NOT CHECKED: {unread}" if unread else ""


def _waiting(name, busy):
    w = limits.working().get("total")
    return {"verdict": "WAITING", "job": name,
            "line": f"WAITING {name}: queued; {busy} job(s) of this run run now" + (f", the account works up to {w} at once" if w else "")}


def _line(r, sib):
    head = f"{r['verdict']} {r['job']}: " + (f"step \"{r['step']}\" " if r["step"] else "") + f"{_min(r['age_s'])} old"
    if sib:
        head += f"; finished siblings took {_min(min(sib))}" + (f" to {_min(max(sib))}" if _min(max(sib)) != _min(min(sib)) else "")
    head += (f"; GitHub shows: {r['annotation']}" if r["annotation"] else "")
    return head + ("; passed " + " and ".join(r["passed"]) if r["passed"] else "")


def _ends(r, limit, now):
    if not r["ends_at"]:
        return "; end time not known"
    if r["verdict"] == "RUNNING":
        return f"; ends by itself by {_clock(r['ends_at'])}"
    late = "ended by now if its own programs obey" if r["ends_at"] < now else "ends by itself"
    return f"; {late} at {_clock(r['ends_at'])} ({limit})"


# ---- reading GitHub ------------------------------------------------------------------------------------------------
def _slug(repo):
    p = Path(str(repo))
    if p.exists():
        slug = ghact.default_repo() if str(repo) == "." else None
        if slug is None:
            from fieldkit.core import sync
            slug = sync._slug(str(p))
        return slug, p
    here = str(repo).lower() == str(ghact.default_repo() or "").lower()
    return str(repo), Path(".") if here else None        # another repository: the files of this folder are not its own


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
    if len(jobs) < 100:
        return jobs
    jobs = ghcore.run_jobs(gh, slug, rid)
    if jobs is None:
        raise Stop(f"NOT CHECKED: only the first 100 jobs of run {rid} could be read")
    return jobs


def _notes_of(node):
    """-> the annotations of one answered check run, or the words that say they were not all read."""
    a = (node or {}).get("annotations")
    if not isinstance(a, dict):
        return "GitHub gave no answer for this job"
    notes = [n for n in a.get("nodes") or [] if n]
    more = (a.get("pageInfo") or {}).get("hasNextPage")
    return "only the first 100 were read" if more and not held_words(notes) else notes


def read_notes(gh, running):
    """-> {job id: its annotations, or the words (str) of the read that failed} for EVERY running job: one GraphQL
    query for each 100 jobs. "Not read" is never "none"."""
    out = {}
    for i in range(0, len(running), NODES):
        out.update(_read_part(gh, running[i:i + NODES]))
    return out


def _read_part(gh, part):
    """-> {job id: annotations or the failure words} for up to NODES jobs, one query."""
    ids = [j["node_id"] for j in part if j.get("node_id")]
    d, why = gh.json("api", "graphql", "-f", "query=" + ANNOTATIONS % json.dumps(ids))
    d = d if isinstance(d, dict) else {}
    nodes = (d.get("data") or {}).get("nodes")
    failed = "" if nodes else _failure(d, why)
    got = {n["id"]: n for n in nodes or [] if n and n.get("id")}
    return {j["id"]: failed or _notes_of(got.get(j.get("node_id"))) for j in part}


def _failure(d, why):
    """-> the words of a GraphQL read that gave no nodes."""
    errors = "; ".join(str(e.get("message")) for e in d.get("errors") or [])
    return " ".join((why or errors or "no answer").split())[:120]


def why(arg, repo=".", gh=None, now=None):
    """-> {'repo','runs':[{'run','state','jobs':[verdicts]}],'held':n,'not_read':n}. Raises Stop('NOT CHECKED ...')."""
    gh, now = gh or ghcore.reader(), now or time.time()
    slug, root = _slug(repo)
    if not slug:
        raise Stop("Name the repository: --repo OWNER/NAME (this folder is not a GitHub checkout).", 2)
    runs = []
    for rid in run_ids(gh, slug, arg):
        jobs = read_jobs(gh, slug, rid)
        if jobs is None:
            runs.append({"run": rid, "state": "GONE", "jobs": [{"verdict": "GONE", "line": f"GONE run {rid}: GitHub no longer has it"}]})
            continue
        runs.append({"run": rid, "state": "read", "jobs": _verdicts(gh, jobs, root, now)})
    held = sum(1 for r in runs for j in r["jobs"] if j["verdict"] == "HELD")
    not_read = sum(1 for r in runs for j in r["jobs"] if j.get("annotations_not_read"))
    return {"repo": slug, "bounds": bounds(root), "runs": runs, "held": held, "not_read": not_read}


def _verdicts(gh, jobs, root, now):
    open_jobs = [j for j in jobs if j.get("status") != "completed"]
    running = [j for j in open_jobs if j.get("status") == "in_progress"]
    notes, b = read_notes(gh, running), bounds(root)
    files = {w: own_jobs(root, w) for w in {j.get("workflow_name") for j in running}}
    return [judge(j, jobs, notes.get(j.get("id"), []), {**b, **own_bounds(j, files.get(j.get("workflow_name")) or {})},
                  now, busy=len(running)) for j in open_jobs]


def _once(key, line, seen):
    if key in seen:
        return []
    seen.add(key)
    return [line]


def _unsaid(verdicts, rid, seen):
    out = []
    for v in verdicts:
        if v["verdict"] == "HELD":
            out += _once((rid, v.get("job")), v["line"], seen)
    unread = [v["annotations_not_read"] for v in verdicts if v.get("annotations_not_read")]
    if unread:
        out += _once((rid, "NOT CHECKED"), f"NOT CHECKED run {rid}: the GitHub errors of {len(unread)} running job(s) "
                                           f"could not be read: {unread[0]}", seen)
    return out


def held_in_run(gh, slug, rid, seen, root=".", now=None):
    """The HELD lines of one run not said before (ship ci-wait --run). `seen` is the set of what was already said.
    A look that could not read says so once. Never raises: a wait must not fail on a look."""
    try:
        return _unsaid(_verdicts(gh, read_jobs(gh, slug, rid) or [], root, now or time.time()), rid, seen)
    except Stop as e:
        return _once((rid, "NOT CHECKED"), e.text, seen)
    except Exception:          # noqa: BLE001 - a look at a held job never ends the wait that asked
        return []


def held_lines(gh, slug, head, seen, root=".", now=None):
    """The same for every unfinished run of the commit `head` (ship ci-wait PR, the merge train)."""
    try:
        d, _w = gh.json("api", f"repos/{slug}/actions/runs?head_sha={head}&per_page=30")
        out = []
        for r in (d or {}).get("workflow_runs") or []:
            if r.get("status") != "completed":
                out += held_in_run(gh, slug, r["id"], seen, root, now)
        return out
    except Exception:          # noqa: BLE001 - as above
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
    if res["not_read"]:
        return "fk gh limits   (the GitHub errors of a running job were NOT read, so held is not ruled out; then ask again)"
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
    return _exit_code(res)


def _exit_code(res):
    """3 a held job, 1 a read that failed, else 0."""
    return 3 if res["held"] else int(bool(res["not_read"]))
