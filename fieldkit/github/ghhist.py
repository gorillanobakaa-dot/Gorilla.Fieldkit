"""`fk gh runs`, `fk gh branches` and `fk gh --since 48h`: what runs, which branches are left over, what happened.

Owner 2026-12-12 (W3, docs/GITHUB-HARNESS.md). READ-ONLY, every repository you can push to (ghcore.reachable), through
the one cached door (ghcore.reader). Nothing here deletes a branch or touches a run: deleting stays `fieldkit ship
prune` (a hard line); a cancel is never offered.

    fk gh runs [--since 24h]       running, queued and failed runs with age and system; queue wait against run time
    fk gh branches                 stale, merged-not-deleted, closed-not-deleted, without a pull request
    fk gh --since 48h|100h|7d      the look-back: merged per day, runs by result and system, queue wait, main red
                                   to green, re-runs that passed (flaky), releases, API calls per hour

Cheap: a finished run never changes, so its jobs are stored once on disk (state/ghnow/jobs/RUN.json) and a second
look-back over the same window costs only the run lists, which the ETag cache answers for free when nothing moved.
What GitHub does not give is printed as NOT MEASURED, never guessed.
"""
from __future__ import annotations

import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import median

from fieldkit.github import ghcore, replaced
from fieldkit.github.ghcore import Stop
from fieldkit.github.ghnow import OS_NAMES, iso, runner_os, ts

NM = "NOT MEASURED"
JOBS_PER_WINDOW = 400              # most finished runs whose jobs one look-back reads (the rest: NOT MEASURED)


def parse_since(text):
    """'48h' | '100h' | '7d' | '90m' -> seconds; None for a bad value."""
    m = re.fullmatch(r"\s*(\d+)\s*([mhd])\s*", str(text or ""))
    if not m:
        return None
    return int(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)]


def human(s):
    if s is None:
        return NM
    s = int(s)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400 * 2:
        return f"{s / 3600:.1f} h"
    return f"{s / 86400:.1f} days"


# ---- runs ---------------------------------------------------------------------------------------------------------
def list_runs(gh, repo, since, pages=5, until=None):
    out = []
    for page in range(1, pages + 1):
        d, _ = gh.json("api", "-X", "GET", f"repos/{repo}/actions/runs", "-f", f"created={iso(since)}..{iso(until)}" if until else f"created=>={iso(since)}",
                       "-f", "per_page=100", "-f", f"page={page}")
        rows = (d or {}).get("workflow_runs") or []
        for r in rows:
            out.append({"repo": repo, "id": r.get("id"), "workflow": r.get("name") or "", "branch": r.get("head_branch"),
                        "sha": r.get("head_sha"), "event": r.get("event"), "status": r.get("status"), "conclusion": r.get("conclusion"),
                        "attempt": r.get("run_attempt") or 1, "created": ts(r.get("created_at")),
                        "started": ts(r.get("run_started_at")), "updated": ts(r.get("updated_at")),
                        "actor": ((r.get("triggering_actor") or {}).get("login")), "url": r.get("html_url")})
        if len(rows) < 100:
            break
    return out


def jobs_of(gh, run, store=True):
    """The jobs of one run: from disk when the run is finished and was read before (it never changes)."""
    f = ghcore.state_dir() / "jobs" / f"{run['id']}-{run['attempt']}.json"
    if run["status"] == "completed":
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    got = ghcore.run_jobs(gh, run["repo"], run["id"], run["attempt"])
    if got is None:
        return None
    jobs = [{"os": runner_os(j.get("labels")), "status": j.get("status"), "conclusion": j.get("conclusion"),
             "created": ts(j.get("created_at")), "started": ts(j.get("started_at")),
             "completed": ts(j.get("completed_at")), "name": j.get("name")} for j in got]
    if store and run["status"] == "completed":
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(jobs), encoding="utf-8")
        except OSError:
            pass
    return jobs


def queue_stats(jobs, now):
    """-> per system {jobs, wait_median_s, wait_max_s, run_median_s} from job timestamps (queued = started - created)."""
    by = {}
    for j in jobs:
        if j.get("conclusion") == "skipped":           # a skipped job never took a runner: it would read as 0 min
            continue
        o = j["os"]
        b = by.setdefault(o, {"wait": [], "run": [], "waiting_now": 0})
        if j["started"] and j["created"] and j["started"] >= j["created"]:
            b["wait"].append(j["started"] - j["created"])
        elif j["status"] in ("queued", "waiting", "pending") and j["created"]:
            b["waiting_now"] += 1
            b["wait"].append(now - j["created"])
        if j["started"] and j["completed"] and j["completed"] >= j["started"]:
            b["run"].append(j["completed"] - j["started"])
    return {o: {"jobs": len(b["wait"]) + 0, "waiting_now": b["waiting_now"],
                "wait_median_s": median(b["wait"]) if b["wait"] else None,
                "wait_max_s": max(b["wait"]) if b["wait"] else None,
                "run_median_s": median(b["run"]) if b["run"] else None} for o, b in by.items()}


def main_spells(runs, now):
    """main red/green per repo: its state now and since when, plus the red-to-green times in the window."""
    out = {}
    by = {}
    for r in runs:
        if r["branch"] in ("main", "master") and r["event"] in ("push", "schedule", "workflow_dispatch") \
                and r["status"] == "completed" and r["conclusion"] in ("success", "failure", "timed_out"):
            by.setdefault((r["repo"], r["workflow"]), []).append(r)
    for (repo, wf), rs in by.items():
        rs.sort(key=lambda r: r["created"] or 0)
        fixes, red_from, state, since = [], None, None, None
        for r in rs:
            red = r["conclusion"] != "success"
            if red and red_from is None:
                red_from = r["created"]
            if not red and red_from is not None:
                fixes.append((r["updated"] or r["created"]) - red_from)
                red_from = None
            if state != red:
                state, since = red, r["created"]
        cur = out.setdefault(repo, {"red": False, "since": None, "red_to_green_s": [], "red_in": [], "workflows": {}})
        cur["workflows"][wf] = {"red": state, "since": since}
        cur["red_to_green_s"] += fixes
        if state:
            cur["red"] = True
            cur["red_in"].append(wf)
            cur["since"] = min(cur["since"] or since, since)
    for repo, c in out.items():
        if not c["red"]:
            c["since"] = max((w["since"] or 0) for w in c["workflows"].values()) or None
    return out


def runs_view(owner=None, repos=None, since_s=86400, gh=None, now=None):
    gh = gh or ghcore.reader()
    now = now or time.time()
    r0 = ghcore.rate(gh)
    ghcore.guard(r0)
    _, rows, _ = ghcore.reachable(gh, owner, repos)
    since = now - since_s
    active = [x["nameWithOwner"] for x in rows if repos or (ts(x.get("pushedAt")) or 0) >= since - 86400]
    with ThreadPoolExecutor(max_workers=ghcore.READERS) as pool:
        runs = [r for chunk in pool.map(lambda n: list_runs(gh, n, since), active) for r in chunk]
    live = [r for r in runs if r["status"] != "completed"]
    failed = [r for r in runs if r["conclusion"] in ("failure", "timed_out")]
    cancelled = [r for r in runs if r["conclusion"] == "cancelled"]
    with ThreadPoolExecutor(max_workers=ghcore.READERS) as pool:
        lj = list(pool.map(lambda r: jobs_of(gh, r), live))
    for r, j in zip(live, lj):
        r["jobs"] = j or []
        r["systems"] = sorted({x["os"] for x in r["jobs"]})
        r["age_s"] = now - (r["created"] or now)
    return {"read_at": now, "since_s": since_s, "repos_read": len(active), "live": live,
            "failed": failed[:50], "cancelled": cancelled[:50], "counts": {
                "running": sum(1 for r in live if r["status"] == "in_progress"),
                "queued": sum(1 for r in live if r["status"] != "in_progress"),
                "failed": len(failed), "cancelled": len(cancelled), "all": len(runs)},
            "api": {"calls": gh.calls, "free_304": getattr(gh, "free", 0)}}


def render_runs(res):
    c = res["counts"]
    L = [f"RUNS  last {human(res['since_s'])}: {c['running']} running, {c['queued']} queued, {c['failed']} failed, "
         f"{c['cancelled']} cancelled (of {c['all']} in {res['repos_read']} repos)", ""]
    for r in sorted(res["live"], key=lambda r: -r["age_s"])[:25]:
        word = "running" if r["status"] == "in_progress" else "WAITING"
        L.append(f"  {word:8} {human(r['age_s']):>8}  {r['repo'].split('/')[-1]}  {r['workflow']} on {r['branch']}  "
                 f"[{', '.join(OS_NAMES.get(o, o) for o in r['systems']) or 'no job yet'}]")
    if res["failed"]:
        L += ["", "Failed"]
        for r in res["failed"][:10]:
            L.append(f"  {r['repo'].split('/')[-1]}  {r['workflow']} on {r['branch']}  run {r['id']}")
    if res["cancelled"]:
        L += ["", f"Cancelled: {len(res['cancelled'])} (who cancelled: {NM} - GitHub does not say; a newer push to the "
                  "same pull request cancels its older run by design)"]
    L += ["", "A waiting run is waiting, not broken. Slow is not stuck.",
          f"({res['api']['calls']} API calls, {res['api']['free_304']} free from the cache)",
          "NEXT: " + (f"fk gh log {res['failed'][0]['id']} --repo {res['failed'][0]['repo']}" if res["failed"] else "fk gh")]
    return "\n".join(L)


# ---- branches -----------------------------------------------------------------------------------------------------
BRANCH_QUERY = ("query($o:String!,$n:String!,$after:String){repository(owner:$o,name:$n){defaultBranchRef{name} "
                "refs(refPrefix:\"refs/heads/\",first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{name "
                "target{... on Commit{committedDate}} associatedPullRequests(first:1,orderBy:{field:UPDATED_AT,"
                "direction:DESC}){nodes{number state}}}}}}")


def branch_kind(b, now, stale_days):
    pr = b.get("pr")
    idle = (now - b["date"]) / 86400 if b.get("date") else None
    if pr and pr["state"] == "OPEN":
        return "open-pr"
    if pr and pr["state"] == "MERGED":
        return "merged-not-deleted"
    if pr and pr["state"] == "CLOSED":
        return "closed-not-deleted"
    if idle is not None and idle >= stale_days:
        return "stale-no-pr"
    return "no-pr"


def read_branches(gh, repo, now, stale_days, pages=20):
    o, n = repo.split("/", 1)
    out, after, default = [], None, None
    for _ in range(pages):
        args = ["api", "graphql", "-f", f"query={BRANCH_QUERY}", "-f", f"o={o}", "-f", f"n={n}"]
        if after:
            args += ["-f", f"after={after}"]
        d, _ = gh.json(*args)
        rep = ((d or {}).get("data") or {}).get("repository") or {}
        default = (rep.get("defaultBranchRef") or {}).get("name") or default
        refs = rep.get("refs") or {}
        for x in refs.get("nodes") or []:
            if not x or x.get("name") == default:
                continue
            prs = ((x.get("associatedPullRequests") or {}).get("nodes") or [])
            b = {"repo": repo, "name": x.get("name"), "date": ts(((x.get("target") or {}).get("committedDate"))),
                 "pr": prs[0] if prs else None}
            b["kind"] = branch_kind(b, now, stale_days)
            b["idle_days"] = round((now - b["date"]) / 86400, 1) if b["date"] else None
            out.append(b)
        pi = refs.get("pageInfo") or {}
        if not pi.get("hasNextPage"):
            break
        after = pi.get("endCursor")
    return out


KINDS = ("merged-not-deleted", "closed-not-deleted", "stale-no-pr", "no-pr", "open-pr")


def branches_view(owner=None, repos=None, gh=None, now=None, stale_days=None):
    from fieldkit.github import ghnow
    gh = gh or ghcore.reader()
    now = now or time.time()
    stale_days = stale_days or (ghnow.config().get("pr") or {}).get("stale_days", 3)
    ghcore.guard(ghcore.rate(gh))
    _, rows, _ = ghcore.reachable(gh, owner, repos)
    with ThreadPoolExecutor(max_workers=ghcore.READERS) as pool:
        bs = [b for chunk in pool.map(lambda r: read_branches(gh, r["nameWithOwner"], now, stale_days), rows) for b in chunk]
    counts = {k: sum(1 for b in bs if b["kind"] == k) for k in KINDS}
    return {"read_at": now, "stale_days": stale_days, "branches": bs, "counts": counts,
            "api": {"calls": gh.calls, "free_304": getattr(gh, "free", 0)}}


def render_branches(res):
    c = res["counts"]
    L = [f"BRANCHES  {c['merged-not-deleted']} merged but not deleted, {c['closed-not-deleted']} closed but not deleted, "
         f"{c['stale-no-pr']} without a pull request for {res['stale_days']}+ days, {c['no-pr']} new without one, "
         f"{c['open-pr']} with an open pull request", ""]
    words = {"merged-not-deleted": "merged", "closed-not-deleted": "closed", "stale-no-pr": "stale"}
    for k in ("merged-not-deleted", "closed-not-deleted", "stale-no-pr"):
        rows = sorted((b for b in res["branches"] if b["kind"] == k), key=lambda b: -(b["idle_days"] or 0))
        for b in rows[:10]:
            pr = f" (#{b['pr']['number']})" if b.get("pr") else ""
            L.append(f"  {words[k]:7} {b['repo'].split('/')[-1]}  {b['name']}{pr}  idle {b['idle_days']} days")
        if len(rows) > 10:
            L.append(f"  ... {len(rows) - 10} more {words[k]} (--json lists all)")
    L += ["", "This list deletes nothing. Deleting a branch on GitHub is only `fieldkit ship prune` (it checks each one).",
          f"({res['api']['calls']} API calls, {res['api']['free_304']} free from the cache)",
          "NEXT: " + ("fieldkit ship prune   (removes merged branches on GitHub, the only way this harness deletes one)"
                      if c["merged-not-deleted"] else "fk gh")]
    return "\n".join(L)


# ---- the look-back ------------------------------------------------------------------------------------------------
def lookback(owner=None, repos=None, since_s=48 * 3600, gh=None, now=None):
    """What happened in the window, across every repository: cached on disk by window, NOT MEASURED where unknown."""
    gh = gh or ghcore.reader()
    now = now or time.time()
    ghcore.guard(ghcore.rate(gh))
    login, rows, scope = ghcore.reachable(gh, owner, repos)
    since = now - since_s
    listed = {x["nameWithOwner"] for x in rows}
    active = [x["nameWithOwner"] for x in rows if repos or (ts(x.get("pushedAt")) or 0) >= since]
    with ThreadPoolExecutor(max_workers=ghcore.READERS) as pool:
        runs = [r for chunk in pool.map(lambda n: list_runs(gh, n, since, pages=10), active) for r in chunk]
    runs = replaced.mark(runs, replaced.api_jobs(gh))       # G19.235: a replaced run is not a red main
    done = sorted((r for r in runs if r["status"] == "completed"), key=lambda r: -(r["created"] or 0))
    sampled = done[:JOBS_PER_WINDOW]
    with ThreadPoolExecutor(max_workers=ghcore.READERS) as pool:
        js = list(pool.map(lambda r: jobs_of(gh, r), sampled))
    jobs = [j for x in js if x for j in x]
    by_result, by_os = {}, {}
    for r in done:
        by_result[r["conclusion"] or "none"] = by_result.get(r["conclusion"] or "none", 0) + 1
    for j in jobs:
        b = by_os.setdefault(j["os"], {})
        b[j["conclusion"] or "none"] = b.get(j["conclusion"] or "none", 0) + 1
    reruns = [r for r in done if r["attempt"] > 1]
    flaky = [r for r in reruns if r["conclusion"] == "success"]
    merged, opened, closed = _pr_counts(gh, scope, since, listed)
    rel = _releases(gh, active, since)
    days = max(since_s / 86400, 1 / 24)
    spells = main_spells(runs, now)
    rate = ghcore.calls_per_hour(since_s, now)
    res = {"read_at": now, "since_s": since_s, "owner": owner or login, "repos_read": len(active),
           "prs": {"merged": merged, "opened": opened, "closed_unmerged": closed,
                   "merged_per_day": round(merged / days, 1) if merged is not None else None},
           "runs": {"total": len(done), "by_result": by_result, "jobs_read": len(jobs),
                    "runs_with_jobs_read": len(sampled), "by_os": by_os,
                    "queue": queue_stats(jobs, now),
                    "cancelled_by": NM + " (GitHub's API does not say who cancelled a run)"},
           "main": {k: {"red": v["red"], "since": v["since"],
                        "red_in": v["red_in"],
                        "red_to_green_median_s": median(v["red_to_green_s"]) if v["red_to_green_s"] else None,
                        "red_spells": len(v["red_to_green_s"])} for k, v in spells.items()},
           "flaky": {"reruns": len(reruns), "passed_on_rerun": len(flaky),
                     "rate": round(len(flaky) / len(done), 3) if done else None},
           "releases": rel,
           "branches_created_deleted": NM + " (GitHub keeps no branch history in the API; see fk gh branches for now)",
           "api_per_hour": rate or NM + " (no rate samples yet in this window: every fk gh call adds one)",
           "api": {"calls": gh.calls, "free_304": getattr(gh, "free", 0)}}
    if len(done) > len(sampled):
        res["runs"]["note"] = f"jobs read for the newest {len(sampled)} of {len(done)} finished runs; older: {NM}"
    return res


def _pr_counts(gh, scope, since, listed):
    q = ("query($m:String!,$o:String!,$c:String!){m:search(query:$m,type:ISSUE,first:1){issueCount} "
         "o:search(query:$o,type:ISSUE,first:1){issueCount} c:search(query:$c,type:ISSUE,first:1){issueCount}}")
    d, _ = gh.json("api", "graphql", "-f", f"query={q}", "-f", f"m=is:pr is:merged merged:>={iso(since)} {scope}",
                   "-f", f"o=is:pr created:>={iso(since)} {scope}",
                   "-f", f"c=is:pr is:closed is:unmerged closed:>={iso(since)} {scope}")
    data = (d or {}).get("data") or {}
    if not data:
        return None, None, None
    return tuple((data.get(k) or {}).get("issueCount") for k in ("m", "o", "c"))


def _releases(gh, repos, since):
    out = []
    for r in repos:
        d, _ = gh.json("api", f"repos/{r}/releases?per_page=20")
        for x in d or []:
            t = ts(x.get("published_at") or x.get("created_at"))
            if x.get("draft") or (t and t >= since):
                out.append({"repo": r, "tag": x.get("tag_name"), "draft": bool(x.get("draft")), "at": t})
    return out


def render_lookback(res):
    p, r, f = res["prs"], res["runs"], res["flaky"]
    per_day = p["merged_per_day"] if p["merged_per_day"] is not None else NM
    L = [f"LOOK-BACK  last {human(res['since_s'])} - {res['owner']}, {res['repos_read']} active repos", "",
         f"Pull requests: {p['merged']} merged ({per_day} per day), {p['opened']} opened, "
         f"{p['closed_unmerged']} closed without merging",
         "Runs: " + (", ".join(f"{v} {k}" for k, v in sorted(r["by_result"].items(), key=lambda kv: -kv[1])) or "none")]
    for o, s in sorted(r["queue"].items()):
        L.append(f"  {OS_NAMES.get(o, o):<9} queue wait median {human(s['wait_median_s'])}, worst {human(s['wait_max_s'])}; "
                 f"run time median {human(s['run_median_s'])}")
    if r.get("note"):
        L.append("  " + r["note"])
    L.append(f"  who cancelled: {r['cancelled_by']}")
    for repo, m in sorted(res["main"].items()):
        state = f"RED in {', '.join(m['red_in'])}" if m["red"] else "green"
        since = time.strftime("%d %b %H:%M", time.localtime(m["since"])) if m["since"] else NM
        fix = f", red to green median {human(m['red_to_green_median_s'])} over {m['red_spells']} spells" if m["red_spells"] else ""
        L.append(f"Main of {repo.split('/')[-1]}: {state} since {since}{fix}")
    rate = f"{f['rate']:.1%}" if f["rate"] is not None else NM
    L.append(f"Flaky: {f['passed_on_rerun']} of {f['reruns']} re-runs passed (re-run pass rate {rate} of all runs)")
    rel = res["releases"]
    L.append(f"Releases: {sum(1 for x in rel if not x['draft'])} published, {sum(1 for x in rel if x['draft'])} drafts")
    a = res["api_per_hour"]
    L.append("API use: " + (f"~{a['core']} REST and ~{a['graphql']} GraphQL calls per hour (measured, {a['samples']} samples)"
                            if isinstance(a, dict) else a))
    L.append(f"Branches created and deleted: {res['branches_created_deleted']}")
    L += [f"({res['api']['calls']} API calls, {res['api']['free_304']} free from the cache)", "NEXT: fk gh runs"]
    return "\n".join(L)


# ---- entry --------------------------------------------------------------------------------------------------------
def window_file(kind, owner, repos, since_s, now):
    import hashlib
    bucket = int(now // 300)                              # a past window is asked again for free within 5 minutes
    key = hashlib.sha1(f"{kind}|{owner}|{','.join(sorted(repos or []))}|{since_s}|{bucket}".encode()).hexdigest()[:12]
    return ghcore.state_dir() / f"{kind}-{key}.json"


def usage():
    return ("fk gh runs [--since 24h]     running, queued, failed and cancelled runs, with age and system\n"
            "fk gh branches               branches left over: merged or closed but not deleted, stale without a PR\n"
            "fk gh --since 48h|100h|7d    what happened: merged per day, runs by result and system, queue wait,\n"
            "                             main red to green, flaky re-runs, releases, API calls per hour\n"
            "  --repo OWNER/NAME   one repo    --owner NAME   one account    --json   data    --fresh   skip the cache\n"
            "Read-only. Deleting a branch is only `fieldkit ship prune`. What GitHub does not say is NOT MEASURED.\n"
            "Examples: fk gh runs     fk gh branches --repo acme/App     fk gh --since 7d --json")


def main(verb, argv=None):
    import argparse
    from fieldkit.core import lowprio
    ap = argparse.ArgumentParser(prog="fieldkit gh " + verb, add_help=False)
    ap.add_argument("--repo", action="append", default=[])
    ap.add_argument("--owner")
    ap.add_argument("--since", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a, rest = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    since_s = parse_since(a.since) if a.since else (86400 if verb == "runs" else 48 * 3600)
    if a.help or rest or since_s is None:
        print(usage())
        print("NEXT: fk gh " + (verb if verb != "since" else "--since 48h"))
        return 0 if a.help else 2
    lowprio.lower()
    now = time.time()
    fn = {"runs": (runs_view, render_runs), "branches": (branches_view, render_branches),
          "since": (lookback, render_lookback)}[verb]
    f = window_file(verb, a.owner, a.repo, since_s, now)
    try:
        res = None
        if not a.fresh:
            try:
                res = json.loads(f.read_text(encoding="utf-8"))
                res["cached"] = True
            except (OSError, ValueError):
                res = None
        if res is None:
            kw = {"owner": a.owner, "repos": a.repo or None}
            if verb != "branches":
                kw["since_s"] = since_s
            res = fn[0](**kw)
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(res), encoding="utf-8")
            except OSError:
                pass
        print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else fn[1](res))
        return 0
    except Stop as e:
        print(e.text)
        print("NEXT: " + ("gh auth login" if "auth login" in e.text else "fk gh --help"))
        return e.code
