"""The network stage of Gorilla.Analytics: every failed workflow run of every repository, paced, resumable.

Per repository (state/analytics/, git-ignored, never published):
  watermarks.json          {repo: {"run_id": N, "at": ISO}}: every failed run up to N is in raw/
  pending/<repo>.json      runs listed but not yet read (a paused run resumes here; the watermark moves only when
                           the queue is empty, so no run is ever skipped)
  raw/<repo>.jsonl         one failed job per line: run, PR, branch, date, failed steps, annotations, log excerpt

Calls: the run list (REST, 100 a page, ETag-cached), then ONE GraphQL query per 10 runs for their failed check runs,
steps and annotations (instead of 1 + N REST calls per run), then a job's log only when its annotations do not name
the failing test and the log is within GitHub's retention (at most LOGS_PER_RUN per run).
"""
import json
import time
from pathlib import Path

from . import engine_py
from .ghclient import Client, Paused

STATUSES = ("failure", "timed_out")
GRAPHQL_BATCH = 10
LOGS_PER_RUN = 3
EXCERPT_MATCHES = 300
EXCERPT_TAIL = 80
EXCERPT_MAX = 32_000
MAX_PAGES = 60

QUERY = """query($ids: [ID!]!) {
  nodes(ids: $ids) {
    ... on WorkflowRun {
      databaseId
      checkSuite {
        checkRuns(first: 60, filterBy: {conclusions: [FAILURE, TIMED_OUT, STARTUP_FAILURE]}) {
          nodes {
            databaseId name conclusion startedAt
            steps(first: 80) { nodes { name number conclusion } }
            annotations(first: 20) { nodes { message title path annotationLevel } }
          }
        }
      }
    }
  }
  rateLimit { remaining resetAt cost }
}"""


def slug(repo):
    return repo.replace("/", "__")


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def list_repos(client, owner):
    """The owner's repositories, archived ones included (their old failures are experience too)."""
    out, page = [], 1
    while page < 20:
        status, body, _ = client.get(f"users/{owner}/repos", {"per_page": 100, "page": page, "type": "owner"})
        if status != 200 or not body:
            break
        out += [r["full_name"] for r in body]
        if len(body) < 100:
            break
        page += 1
    return sorted(out)


_RUN_TEXT = {"workflow": "name", "branch": "head_branch", "sha": "head_sha", "event": "event",
             "created": "created_at", "url": "html_url"}


def _pr_of(r):
    return ((r.get("pull_requests") or [{}])[0] or {}).get("number") or ""


def _run_row(r, status_name):
    row = {k: r.get(v) or "" for k, v in _RUN_TEXT.items()}
    return row | {"id": r["id"], "node_id": r.get("node_id", ""), "attempt": r.get("run_attempt") or 1,
                  "conclusion": r.get("conclusion") or status_name, "pr": _pr_of(r)}


def list_new_runs(client, repo, above, cut=None):
    """Failed runs with id > `above`, oldest first. Raises Paused when the listing could not finish.
    A listing that hit MAX_PAGES with more to read adds its status to `cut` (it is not complete)."""
    seen = {}
    for status_name in STATUSES:
        for page in range(1, MAX_PAGES + 1):
            status, body, _ = client.get(f"repos/{repo}/actions/runs",
                                         {"status": status_name, "per_page": 100, "page": page})
            if status in (404, 403) and page == 1:
                return []                         # Actions off, or no access: nothing to mine
            if status != 200 or not body:
                break
            runs = body.get("workflow_runs") or []
            fresh = [r for r in runs if r.get("id", 0) > above]
            seen.update({r["id"]: _run_row(r, status_name) for r in fresh})
            if len(fresh) < len(runs) or len(runs) < 100:
                break
            cut += [status_name] * (page == MAX_PAGES) if cut is not None else []
    return [seen[k] for k in sorted(seen)]


def excerpt_from(lines):
    """The lines that matter in a log: every error-kind or test line (at most EXCERPT_MATCHES) and the last
    EXCERPT_TAIL lines, in order, at most EXCERPT_MAX characters."""
    keep, tail, n = [], [], 0
    for i, raw in enumerate(lines):
        t = engine_py.clean(raw)
        tail.append((i, raw))
        if len(tail) > EXCERPT_TAIL:
            tail.pop(0)
        if n < EXCERPT_MATCHES and t and (engine_py.kind_of(t[:400]) or engine_py.test_id(t)):
            keep.append((i, raw))
            n += 1
    merged = sorted(dict(keep + tail).items())
    text = "\n".join(line for _, line in merged)
    return text[-EXCERPT_MAX:]


def _ann_text(a):
    return (a.get("message") or "") + ("\n" + a["title"] if a.get("title") else "")


def _names_a_test(anns):
    return any(engine_py.test_id(engine_py.clean(x)) for a in anns for x in engine_py._lines(a))


def check_runs_graphql(client, runs):
    """{run id: [check run dicts]} for a batch of runs, in one GraphQL call; None when GraphQL failed."""
    ids = [r["node_id"] for r in runs if r.get("node_id")]
    if not ids:
        return {}
    status, body = client.graphql(QUERY, {"ids": ids})
    if status != 200 or not body or body.get("errors") and not body.get("data"):
        return None
    out = {}
    for node in (body.get("data") or {}).get("nodes") or []:
        if not node or not node.get("databaseId"):
            continue
        checks = (node.get("checkSuite") or {}).get("checkRuns") or {}
        cr = checks.get("nodes")
        if cr is None:
            continue
        out[node["databaseId"]] = [{
            "job_id": c.get("databaseId"), "name": c.get("name") or "", "conclusion": (c.get("conclusion") or "").lower(),
            "started": c.get("startedAt") or "",
            "failed_steps": [s["name"] for s in ((c.get("steps") or {}).get("nodes") or [])
                             if (s.get("conclusion") or "").upper() in ("FAILURE", "TIMED_OUT")],
            "annotations": [_ann_text(a) for a in ((c.get("annotations") or {}).get("nodes") or [])
                            if (a.get("annotationLevel") or "").upper() in ("FAILURE", "")]}
            for c in cr]
    return out


def _jobs_of(client, repo, run):
    status, body, _ = client.get(f"repos/{repo}/actions/runs/{run['id']}/jobs", {"filter": "latest", "per_page": 100})
    if status in (404, 410):                 # the run was deleted: there is nothing left to read
        return []
    if status != 200 or not body:            # not "no failed job": the run stays in the queue for the next round
        raise Paused(f"GitHub answered {status} for the jobs of run {run['id']}")
    return body.get("jobs") or []


def check_runs_rest(client, repo, run):
    out = []
    for j in _jobs_of(client, repo, run):
        if j.get("conclusion") not in ("failure", "timed_out", "startup_failure"):
            continue
        st, anns, _ = client.get(f"repos/{repo}/check-runs/{j['id']}/annotations", {"per_page": 50})
        out.append({"job_id": j["id"], "name": j.get("name") or "", "conclusion": j.get("conclusion"),
                    "started": j.get("started_at") or "",
                    "failed_steps": [s["name"] for s in j.get("steps") or [] if s.get("conclusion") in ("failure", "timed_out")],
                    "annotations": [_ann_text(a) for a in (anns or [])] if st == 200 else []})
    return out


def job_records(client, repo, run, jobs, logs=True):
    recs, fetched = [], 0
    for j in jobs or [{"job_id": "", "name": run["workflow"], "failed_steps": [], "annotations": []}]:
        excerpt, log_status = "", "not-needed"
        if j["job_id"] and not _names_a_test(j["annotations"]):
            if not logs:
                log_status = "skipped"
            elif fetched >= LOGS_PER_RUN:
                log_status = "per-run-cap"
            else:
                lines = client.log_lines(f"repos/{repo}/actions/jobs/{j['job_id']}/logs")
                fetched += 1
                if lines is None:
                    log_status = "gone"
                else:
                    excerpt, log_status = excerpt_from(lines), "ok"
        recs.append({"repo": repo, "run_id": run["id"], "job_id": j["job_id"], "workflow": run["workflow"],
                     "job_name": j["name"], "branch": run["branch"], "sha": run["sha"], "event": run["event"],
                     "pr": run["pr"], "created": run["created"], "attempt": run["attempt"],
                     "conclusion": j.get("conclusion") or run["conclusion"],
                     "url": (f"https://github.com/{repo}/actions/runs/{run['id']}/job/{j['job_id']}"
                             if j["job_id"] else run["url"]),
                     "failed_steps": j["failed_steps"], "annotations": j["annotations"], "excerpt": excerpt,
                     "log": log_status})
    return recs


def _cut_of(pending):
    return pending.get("truncated") or []


def collect_repo(client, repo, root, logs=True, now=time.time):
    """Read every new failed run of `repo` into raw/. -> {"repo", "runs", "jobs", "watermark", "paused"}"""
    root = Path(root)
    marks = _read(root / "watermarks.json", {})
    pend_file = root / "pending" / f"{slug(repo)}.json"
    pending = _read(pend_file, None)
    above = (marks.get(repo) or {}).get("run_id", 0)
    if pending is None:
        cut = []
        runs = list_new_runs(client, repo, above, cut)
        if not runs:
            return {"repo": repo, "runs": 0, "jobs": 0, "watermark": above, "paused": "", "truncated": cut}
        pending = {"top": runs[-1]["id"], "runs": runs, "truncated": cut}
        _write(pend_file, pending)
    done_runs = done_jobs = 0
    raw = root / "raw" / f"{slug(repo)}.jsonl"
    raw.parent.mkdir(parents=True, exist_ok=True)
    try:
        while pending["runs"]:
            batch = pending["runs"][:GRAPHQL_BATCH]
            by_run = check_runs_graphql(client, batch)
            for run in batch:
                jobs = (by_run or {}).get(run["id"])
                if jobs is None:
                    jobs = check_runs_rest(client, repo, run)
                recs = job_records(client, repo, run, jobs, logs=logs)
                with raw.open("a", encoding="utf-8", newline="\n") as f:
                    for r in recs:
                        f.write(json.dumps(r, ensure_ascii=False) + "\n")
                done_runs += 1
                done_jobs += len(recs)
                pending["runs"].pop(0)
                _write(pend_file, pending)
    except Paused as p:
        return {"repo": repo, "runs": done_runs, "jobs": done_jobs, "watermark": above, "paused": p.why,
                "reset": p.reset, "left": len(pending["runs"]), "truncated": _cut_of(pending)}
    marks[repo] = {"run_id": pending["top"], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now()))}
    _write(root / "watermarks.json", marks)
    try:
        pend_file.unlink()
    except OSError:
        pass
    return {"repo": repo, "runs": done_runs, "jobs": done_jobs, "watermark": pending["top"], "paused": "",
            "truncated": _cut_of(pending)}


def _round_facts(rows, repos):
    """What a status line needs about the round: the cut listings and how many rounds a full crawl takes."""
    left = [r for r in repos if r not in {x["repo"] for x in rows}]
    paused = any(r.get("paused") for r in rows)
    reached = max(1, len(rows) - paused)
    return {"truncated": [r["repo"] for r in rows if r.get("truncated")],
            "rounds_needed": (1 + -(-len(left) // reached)) if paused else 0}


def collect(repos, root, client=None, logs=True):
    """Every repo in turn; stops at the first pause (the limit is shared, the next repo would pause too)."""
    client = client or Client()
    rows = []
    for repo in repos:
        try:
            row = collect_repo(client, repo, root, logs=logs)
        except Paused as p:
            row = {"repo": repo, "runs": 0, "jobs": 0, "paused": p.why, "reset": p.reset}
        rows.append(row)
        if row.get("paused"):
            break
    return {"repos": rows, "calls": client.calls, "free_304": client.free, "waited_s": round(client.waited_s, 1),
            **_round_facts(rows, repos),
            "paused": next((r["paused"] for r in rows if r.get("paused")), ""),
            "reset": next((r.get("reset", 0) for r in rows if r.get("paused")), 0),
            "not_reached": [r for r in repos if r not in {x["repo"] for x in rows}]}
