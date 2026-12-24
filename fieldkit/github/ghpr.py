"""`fieldkit gh pr [N]` and `fieldkit gh log RUN|PR`: each open pull request with its checks, and why a check failed.

Owner 2026-12-12 (W3, design: docs/GITHUB-HARNESS.md). READ-ONLY. Built on the reader and cache of ghnow.py.

    fk gh pr                 every open pull request of every repo you own (or --repo OWNER/NAME, OWNER)
    fk gh pr 42 --repo O/N   one pull request, every check with how long it has queued or run
    fk gh log 42 --repo O/N  the failed check's useful lines (a PR number or a run id)
    all take --json and --fresh

LONG HORIZON: a verdict never rests on time alone. STUCK WITH PROOF needs a check that GitHub still lists as running
past the job limit (data: ghnow.yaml `pr`); a queue or a slow run is WAITING or MOVING, and the page says for how long.
Verdict words are fixed (small models): MOVING, WAITING FOR RUNNERS, STUCK WITH PROOF, RED: own fault, RED: not proven,
STALE n days, plus CONFLICTING, BEHIND MAIN, GREEN, DRAFT, NO CI.
"""
from __future__ import annotations

import json
import re
import sys
import time

from fieldkit.github import ghcore, ghnow
from fieldkit.github.ghcore import Stop
from fieldkit.github.ghnow import ts

PR_DETAIL = ("query($q:String!,$after:String){search(query:$q,type:ISSUE,first:50,after:$after){"
             "issueCount pageInfo{hasNextPage endCursor} nodes{... on PullRequest{"
             "number title isDraft mergeable mergeStateStatus createdAt updatedAt headRefName headRefOid "
             "repository{nameWithOwner defaultBranchRef{target{... on Commit{statusCheckRollup{state}}}}} "
             "commits(last:1){nodes{commit{statusCheckRollup{state contexts(first:100){totalCount nodes{"
             "... on CheckRun{__typename name status conclusion startedAt completedAt detailsUrl} "
             "... on StatusContext{__typename context state createdAt targetUrl}}}}}}}}}}}")

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
RUN_URL = re.compile(r"/actions/runs/(\d+)(?:/job/(\d+))?")

def cfg():
    return ghnow.config().get("pr") or {}

# ---- verdicts -----------------------------------------------------------------------------------------------------
def check_row(n, now):
    """One check (CheckRun or StatusContext) -> a plain row with its state and age in seconds."""
    if n.get("__typename") == "StatusContext":
        st = (n.get("state") or "").upper()
        state = {"SUCCESS": "ok", "PENDING": "waiting", "EXPECTED": "waiting"}.get(st, "red")
        return {"name": n.get("context"), "state": state, "age_s": None, "url": n.get("targetUrl")}
    status, concl = (n.get("status") or "").upper(), (n.get("conclusion") or "").upper()
    start = ts(n.get("startedAt"))
    if status == "COMPLETED":
        state = "ok" if concl in ("SUCCESS", "NEUTRAL", "SKIPPED") else ("cancelled" if concl == "CANCELLED" else "red")
        age = None
    elif status == "IN_PROGRESS":
        state, age = "running", (now - start) if start else None
    else:                                     # QUEUED, WAITING, PENDING, REQUESTED
        state, age = "queued", None
    return {"name": n.get("name"), "state": state, "age_s": age, "url": n.get("detailsUrl"),
            "conclusion": concl.lower() or None}

def judge(pr, main_roll, now, c=None):
    """-> (verdict, why, next). The verdict is one of a fixed list; see the module docstring."""
    c = c or cfg()
    checks = pr["checks"]
    red = [x for x in checks if x["state"] == "red"]
    if not red and pr.get("rollup") in ("FAILURE", "ERROR"):     # GitHub's own sum: a red check past the ones read
        red = [{"name": f"a check past the first {len(checks)} read (GitHub's rollup says {pr['rollup'].lower()})"}]
    running = [x for x in checks if x["state"] == "running"]
    queued = [x for x in checks if x["state"] == "queued"]
    idle_days = int((now - pr["updated"]) // 86400) if pr.get("updated") else 0
    n = pr["number"]
    # `fk gh log N` alone answers "Name the repo" (2026-12-22): the printed command must run as it is
    log = f"fk gh log {n}" + (f" --repo {pr['repo']}" if pr.get("repo") else "")
    if pr["mergeable"] == "CONFLICTING":
        return "CONFLICTING", "it no longer merges cleanly with main", f"fk gh update {n}"
    stuck = [x for x in running if x["age_s"] and x["age_s"] > c.get("job_limit_min", 360) * 60]
    if stuck:
        x = stuck[0]
        return ("STUCK WITH PROOF", f"{x['name']} is still listed as running after {int(x['age_s'] // 60)} min, "
                f"past GitHub's {c.get('job_limit_min', 360)} min job limit", log)
    if red:
        names = ", ".join(x["name"] for x in red[:3])
        if main_roll == "SUCCESS":
            return "RED: own fault", f"{names} fails here and main is green", log
        return "RED: not proven", f"{names} fails; main is not green, so the cause is not proven yet", log
    if running:
        old = max(x["age_s"] or 0 for x in running)
        return "MOVING", f"{len(running)} running, the longest {int(old // 60)} min", "wait: fieldkit ship ci-wait " + str(n)
    if queued:
        return "WAITING FOR RUNNERS", f"{len(queued)} queued", "fk gh   (see the free runners)"
    if idle_days >= c.get("stale_days", 3):
        return f"STALE {idle_days} days", f"nothing has happened for {idle_days} days", f"fk gh pr {n}"
    if pr["merge_state"] == "BEHIND":
        return "BEHIND MAIN", "main moved on; the branch lacks its newest commits", f"fk gh update {n}"
    if pr["draft"]:
        return "DRAFT", "marked as a draft", f"fk gh pr {n}"
    if not checks:
        return "NO CI", "no checks have started on this head", f"fk gh pr {n}"
    return "GREEN", "every check passed", f"fieldkit ship ci-wait {n}"

# ---- reading ------------------------------------------------------------------------------------------------------
def read(gh, scope, now, pages=4):
    """-> (PR dicts with checks, verdicts not yet applied). scope: `user:NAME`, `org:NAME` or `repo:O/N` words."""
    out, after = [], None
    for _ in range(pages):
        args = ["api", "graphql", "-f", f"query={PR_DETAIL}", "-f", f"q=is:pr is:open archived:false {scope}"]
        if after:
            args += ["-f", f"after={after}"]
        d, why = gh.json(*args)
        if d is None:
            raise Stop("GitHub did not answer: " + (why.strip().splitlines() or ["no reason given"])[0][:140])
        s = ((d.get("data") or {}).get("search")) or {}
        for n in s.get("nodes") or []:
            if not n:
                continue
            repo = n.get("repository") or {}
            main = (((repo.get("defaultBranchRef") or {}).get("target") or {}).get("statusCheckRollup") or {}).get("state")
            c = ((n.get("commits") or {}).get("nodes") or [{}])[0].get("commit") or {}
            roll = c.get("statusCheckRollup") or {}
            checks = [check_row(x, now) for x in (roll.get("contexts") or {}).get("nodes") or [] if x]
            pr = {"repo": repo.get("nameWithOwner"), "number": n.get("number"), "title": (n.get("title") or "")[:70],
                  "branch": n.get("headRefName"), "head": (n.get("headRefOid") or "")[:10], "draft": bool(n.get("isDraft")),
                  "mergeable": n.get("mergeable"), "merge_state": n.get("mergeStateStatus"),
                  "created": ts(n.get("createdAt")), "updated": ts(n.get("updatedAt")), "checks": checks,
                  "main": main, "rollup": roll.get("state"), "head_sha": n.get("headRefOid"),
                  "checks_total": (roll.get("contexts") or {}).get("totalCount")}
            pr["age_days"] = round((now - pr["created"]) / 86400, 1) if pr["created"] else None
            pr["verdict"], pr["why"], pr["next"] = judge(pr, main, now)
            out.append(pr)
        pi = s.get("pageInfo") or {}
        if not pi.get("hasNextPage"):
            break
        after = pi.get("endCursor")
    return out

def scope_of(owner, repos, gh):
    """-> (search scope words, the set of repositories that are yours): every repo you can push to, by default."""
    _, rows, scope = ghcore.reachable(gh, owner, repos)
    return scope, {x["nameWithOwner"] for x in rows}

ORDER = ["STUCK WITH PROOF", "RED: own fault", "RED: not proven", "CONFLICTING", "BEHIND MAIN", "WAITING FOR RUNNERS",
         "MOVING", "STALE", "NO CI", "DRAFT", "GREEN"]

def rank(pr):
    v = pr["verdict"]
    return next((i for i, w in enumerate(ORDER) if v.startswith(w)), len(ORDER))

def snapshot(owner=None, repos=None, gh=None, now=None):
    gh = gh or ghcore.reader()
    now = now or time.time()
    r0 = ghcore.rate(gh)
    ghcore.guard(r0)
    scope, mine = scope_of(owner, repos, gh)
    prs = sorted((p for p in read(gh, scope, now) if not mine or p["repo"] in mine),
                 key=lambda p: (rank(p), p["repo"] or "", p["number"]))
    counts = {}
    for p in prs:
        k = re.sub(r" \d+ days$", "", p["verdict"]) if p["verdict"].startswith("STALE") else p["verdict"]
        counts[k] = counts.get(k, 0) + 1
    return {"read_at": now, "prs": prs, "counts": counts, "calls": gh.calls, "free_304": getattr(gh, "free", 0),
            "rate_left": r0["core_remaining"], "graphql_left": r0["graphql_remaining"]}

# ---- the page -----------------------------------------------------------------------------------------------------
def mins(s):
    return f"{int(s // 60)} min" if s is not None else ""

def render(res, number=None):
    prs = [p for p in res["prs"] if number is None or p["number"] == number]
    if not prs:
        return "No open pull request" + (f" #{number}" if number else "") + " found.\nNEXT: fk gh"
    L = []
    if number is None:
        L.append("PULL REQUESTS  " + ", ".join(f"{v} {k}" for k, v in res["counts"].items()))
    for p in prs:
        L.append(f"#{p['number']} {p['repo']}  {p['verdict']}  - {p['title']}")
        L.append(f"    {p['why']}; open {p['age_days']} days")
        if number is not None:
            for x in p["checks"]:
                L.append(f"    {x['state']:9} {x['name']} {mins(x['age_s'])}".rstrip())
            L.append(f"    head {p['head']}  mergeable {p['mergeable']}  main {p['main'] or 'unknown'}")
    L.append(f"{res['calls']} API calls; {res['rate_left']} reads left this hour")
    top = prs[0]
    L.append("NEXT: " + top["next"])
    return "\n".join(L)

# ---- logs ---------------------------------------------------------------------------------------------------------
POST_JOB = re.compile(r"^(?:##\[group\])?(?:Post job cleanup|Post Run |Cleaning up orphan processes)")
NOISE = re.compile(r"(?i)failed to hardlink|node\.js \d+ is deprecated")
FAILED_ID = re.compile(r"^(?:FAILED|ERROR)\s+(\S+::\S+)", re.M)
# A job that runs nothing itself and only sums up other jobs prints one "NAME: RESULT" per part (tests.yml, the
# step "every shard of this OS passed"). Its cause is the part that did not pass, never a lesson from its own text.
_RESULT = r"(?:success|failure|cancelled|skipped|timed_out)"
SUM_LINE = re.compile(r"^(?:[A-Za-z][\w .-]{1,40}: " + _RESULT + r"(?:, |$))+$")
SUM_PART = re.compile(r"([A-Za-z][\w .-]{1,40}): (failure|cancelled|timed_out)")

def clean(text):
    return re.sub(r"(?m)^\d{4}-\d\d-\d\dT\S+Z ", "", ANSI.sub("", text or "").replace("\r", ""))

def digest(text):
    """-> the useful part of a log: first error, failing test ids, tail, and the triage signature or UNRECOGNIZED."""
    text = clean(text)
    out = {"first_error": None, "failed_tests": [], "tail": [], "signature": "UNRECOGNIZED", "cause": None, "also": []}
    if not text.strip():
        return out
    lines = text.splitlines()
    end = next((i for i, ln in enumerate(lines) if POST_JOB.search(ln)), len(lines))
    lines = lines[:end] or lines                         # the tail ends where the test step ended, not in cleanup
    strong = re.compile(r"^(?:E {3}|FAILED |ERROR )|AssertionError|Traceback|##\[error\]")
    rx = re.compile(r"(?i)(\berror\b|\bfailed\b|traceback|assertionerror|##\[error\])")
    for pick in (strong, rx):                            # a test's own failure line beats a warning that says failed
        hit = next((ln for ln in lines if pick.search(ln.strip()) and not NOISE.search(ln)), None)
        if hit:
            out["first_error"] = hit.strip()[:240]
            break
    seen = []
    for m in FAILED_ID.finditer(text):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    out["failed_tests"] = seen[:30]
    out["tail"] = [ln[:200] for ln in lines[-12:] if ln.strip()]
    parts = [part for ln in lines if SUM_LINE.match(ln.strip()) for part in SUM_PART.findall(ln)]
    try:
        from fieldkit.build import triage
        t = triage.triage_text(text)
        # The cause is a lesson that matches the failure's own lines. A lesson that matches a line elsewhere in the log
        # is the cause only when no test is named (2026-12-22: three reds with a named failing test were labelled
        # ci-shard-timeout and ci-reuse-stays-zero, after lines that every run of that day printed).
        found = t.get("matches") or []
        own = [m for m in found if m.get("matched_in") == "errors"]
        pick = own or ([] if out["failed_tests"] or parts else found)
        if pick:
            out["signature"], out["cause"] = pick[0].get("id"), pick[0].get("cause")
        out["also"] = [m.get("id") for m in found if not pick or m is not pick[0]][:3]
    except Exception:                                    # the log page must never fail on a signature file
        pass
    if parts and not out["failed_tests"] and out["signature"] == "UNRECOGNIZED":
        out["signature"] = "sum-of-jobs"
        out["cause"] = ("This job ran no test: it sums up other jobs, and "
                        + ", ".join(f"{name} ended as {result}" for name, result in parts[:4])
                        + ". The cause is in that job: read its own lines on this page.")
    return out

def fetch_log(gh, repo, job_id):
    """-> (text, reason). One plain reason when the log cannot be read (queued job, expired, not found)."""
    rc, out = gh("api", f"repos/{repo}/actions/jobs/{job_id}/logs")
    if rc != 0:
        low = out.lower()
        if "blobnotfound" in low or "404" in low or "not found" in low or "410" in low:
            return "", "the log is not there (the job is queued, still starting, or GitHub already dropped it)"
        return "", "the log could not be read: " + (out.strip().splitlines() or ["no reason"])[0][:120]
    if not out.strip():
        return "", "the log is empty (the job has not printed anything yet)"
    return out, ""

def _job_pages(gh, repo, run_id, flt):
    """Every job of the run for one attempt filter, all pages (a matrix run has more than 100 jobs)."""
    jobs = []
    for page in range(1, 51):
        d, why = gh.json("api", f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100&filter={flt}&page={page}")
        if d is None:
            raise Stop("Could not read run " + str(run_id) + ": " + (why.strip().splitlines() or ["?"])[0][:120])
        got = d.get("jobs") or []
        jobs += got
        if len(got) < 100:
            break
    return jobs


def failed_jobs(gh, repo, run_id):
    """Every failed job of the run: all pages, not only the first. Latest attempt first; if it shows none failed, every
    attempt, then cancelled/action_required jobs from the SAME all-attempts list (read once: G19.95)."""
    bad_now = ("failure", "timed_out", "startup_failure")
    read = {}
    for flt, bad_set in (("latest", bad_now), ("all", bad_now), ("all", bad_now + ("cancelled", "action_required"))):
        if flt not in read:
            read[flt] = _job_pages(gh, repo, run_id, flt)
        bad = [j for j in read[flt] if (j.get("conclusion") or "") in bad_set]
        if bad:
            return bad
    return []

def failed_run_of_head(gh, repo, sha):
    """-> [{url}] of the newest failed run of this head commit: the check list GitHub gives stops at 100 checks."""
    d, _ = gh.json("api", f"repos/{repo}/actions/runs?head_sha={sha}&per_page=20")
    for r in (d or {}).get("workflow_runs") or []:
        if r.get("conclusion") in ("failure", "timed_out"):
            return [{"url": r.get("html_url") or f"/actions/runs/{r.get('id')}"}]
    return []

def log_for(target, repo, gh=None, now=None):
    """target: a run id (large number) or a PR number. -> {repo, run, jobs:[{name, id, reason|digest}]}."""
    gh = gh or ghcore.reader()
    if not repo:
        raise Stop("Name the repo: fk gh log " + str(target) + " --repo OWNER/NAME", 2)
    run_id, jobs = None, []
    if int(target) >= 10_000_000:                       # a run id
        run_id = int(target)
        jobs = failed_jobs(gh, repo, run_id)
    else:                                               # a PR number: its newest failed run
        pr = next((p for p in read(gh, f"repo:{repo}", now or time.time()) if p["number"] == int(target)), None)
        if pr is None:
            raise Stop(f"No open pull request #{target} in {repo}.", 1)
        bad = [x for x in pr["checks"] if x["state"] == "red" and x.get("url")]
        if not bad and pr.get("rollup") in ("FAILURE", "ERROR") and pr.get("head_sha"):
            bad = failed_run_of_head(gh, repo, pr["head_sha"])
        if not bad:
            return {"repo": repo, "run": None, "jobs": [], "note": f"#{target} has no failed check ({pr['verdict']})"}
        m = RUN_URL.search(bad[0]["url"] or "")
        if not m:
            return {"repo": repo, "run": None, "jobs": [], "note": "the failed check has no run page (an outside status)"}
        run_id = int(m.group(1))
        jobs = failed_jobs(gh, repo, run_id)
    out = []
    for j in jobs[:6]:
        text, why = fetch_log(gh, repo, j["id"])
        row = {"name": j.get("name"), "id": j["id"]}
        row.update({"unreadable": why} if why else digest(text))
        out.append(row)
    return {"repo": repo, "run": run_id, "jobs": out,
            "note": None if out else f"run {run_id} has no failed job (it may still run, or it passed)"}

def render_log(res):
    L = []
    if res.get("note"):
        L.append(res["note"])
    for j in res["jobs"]:
        L.append(f"JOB {j['name']}  (run {res['run']})")
        if j.get("unreadable"):
            L.append("    " + j["unreadable"])
            continue
        L.append(f"    first error: {j['first_error'] or 'none found'}")
        if j["failed_tests"]:
            L.append("    failing tests: " + ", ".join(j["failed_tests"][:8]) + (" ..." if len(j["failed_tests"]) > 8 else ""))
        L.append(f"    known cause: {j['signature']}" + (f" - {j['cause']}" if j.get("cause") else ""))
        if j.get("also"):
            L.append("    also in the log (not what failed): " + ", ".join(j["also"]))
        L.extend("    | " + t for t in j["tail"][-6:])
    L.append("NEXT: " + ("fieldkit triage-learn   (teach it this failure)" if any(
        j.get("signature") == "UNRECOGNIZED" for j in res["jobs"]) else "fk gh pr"))
    return "\n".join(L)

# ---- entry --------------------------------------------------------------------------------------------------------
def usage():
    return ("fk gh pr [N]          open pull requests with a verdict each; N = one in detail (every check and its age)\n"
            "fk gh log N|RUN       why a check failed: first error, failing tests, known cause or UNRECOGNIZED\n"
            "  --repo OWNER/NAME   narrow to one repo (needed for log)    OWNER   every repo of that owner\n"
            "  --json              everything as data                      --fresh   skip the 30 s cache\n"
            "Verdicts: MOVING, WAITING FOR RUNNERS, STUCK WITH PROOF, RED: own fault, RED: not proven, STALE n days,\n"
            "CONFLICTING, BEHIND MAIN, GREEN, DRAFT, NO CI. Read-only: nothing is cancelled or restarted.\n"
            "Examples: fk gh pr     fk gh pr 1163 --repo acme/App     fk gh log 1163 --repo acme/App")

def main(verb, argv=None):
    import argparse
    from fieldkit.core import lowprio
    ap = argparse.ArgumentParser(prog="fieldkit gh " + verb, add_help=False)
    ap.add_argument("target", nargs="?")
    ap.add_argument("--repo", action="append", default=[])
    ap.add_argument("--owner")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a, rest = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    if a.help or rest or (verb == "log" and not a.target) or (a.target and not str(a.target).isdigit()):
        print(usage())
        print("NEXT: fk gh " + verb)
        return 0 if a.help else 2
    lowprio.lower()
    try:
        if verb == "log":
            res = log_for(a.target, a.repo[0] if a.repo else None)
            print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else render_log(res))
            return 0
        key = ("pr", a.owner or "@me", ",".join(sorted(a.repo)))
        res = None if a.fresh else _cached(key)
        if res is None:
            res = snapshot(a.owner, a.repo or None)
            _save(key, res)
        number = int(a.target) if a.target else None
        if a.json:
            shown = dict(res, prs=[p for p in res["prs"] if number is None or p["number"] == number])
            print(json.dumps(shown, indent=1, ensure_ascii=False))
        else:
            print(render(res, number))
        return 0
    except Stop as e:
        print(e.text)
        print("NEXT: " + ("gh auth login" if "auth login" in e.text else "fk gh --help"))
        return e.code

def _file(key):
    import hashlib
    from pathlib import Path
    from fieldkit.core import settings
    import os
    base = Path(os.environ.get("FIELDKIT_GHNOW_DIR") or (Path(settings.state_root()) / "state" / "ghnow"))
    return base / ("ghpr-" + hashlib.sha1("|".join(key).encode()).hexdigest()[:12] + ".json")

def _cached(key, ttl=ghnow.CACHE_TTL):
    try:
        d = json.loads(_file(key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if time.time() - d.get("read_at", 0) <= ttl else None

def _save(key, res):
    try:
        f = _file(key)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(res), encoding="utf-8")
    except OSError:
        pass
