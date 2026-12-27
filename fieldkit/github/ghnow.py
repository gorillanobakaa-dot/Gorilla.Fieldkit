"""`fieldkit gh` (alias `fk gh`): a GitHub sitrep - what runs, what waits, what is free, right now.

Owner 2026-12-12: "how many CIs, how many PRs are running, how many slots are available out of 21 Linux, 20 Windows
and 5 macOS, what is in the queue ... an answer to what is going on now."

READ-ONLY. It never cancels, re-runs or touches anything: a job that waits is shown as waiting, never as broken.
Cheap: per repo two runs calls (in progress, queued) plus the jobs of those runs only, one GraphQL query for all the
open pull requests, a 30 second cache so many sessions cost one read, at most 4 readers at below-normal priority,
and a stop (one plain line) when the API rate limit is low. Plan limits are data: fieldkit/github/ghnow.yaml.

    fieldkit gh [OWNER] [--repo OWNER/NAME ...] [--all] [--json] [--watch [SECONDS]] [--limits linux=21,...]
    fieldkit ci now ...                      (the same)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
CACHE_TTL = 30
READERS = 4
OS_NAMES = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
FULL_PCT = 90                          # GitHub hands a freed computer on after a few seconds, short jobs (median 64 s)
                                       # never let the count touch the total: 36 of 40 with 102 waiting (05:52) is full
STALL_MIN = 10                         # jobs waiting this long with the account under half used: name it a STALL
PR_STATES = ("conflicting", "red", "running", "waiting", "green", "no_ci")


# ---- data ---------------------------------------------------------------------------------------------------------
def config():
    from fieldkit.github import limits
    cfg = load_yaml((HERE / "ghnow.yaml").read_text(encoding="utf-8")) or {}
    a = limits.absolute()
    cfg["limits"] = {k: a[k] for k in limits.OSES}          # the one source: limits.yaml (measured, else seen live)
    cfg["account_total"] = a["total"]                        # GitHub limits the account as a whole, not per system
    return cfg


def parse_limits(text, base):
    """'linux=25,windows=20' -> base updated; a bad pair is ignored."""
    out = dict(base)
    for pair in (text or "").split(","):
        k, _, v = pair.partition("=")
        if k.strip().lower() in out and v.strip().isdigit():
            out[k.strip().lower()] = int(v)
    return out


def runner_os(labels):
    """-> 'linux' | 'windows' | 'macos' | 'self-hosted' | 'other' from the job's runner labels."""
    ls = [str(x).lower() for x in labels or []]
    if "self-hosted" in ls:
        return "self-hosted"
    for x in ls:
        if x.startswith(("ubuntu", "linux")):
            return "linux"
        if x.startswith("windows"):
            return "windows"
        if x.startswith("macos"):
            return "macos"
    return "other"


def ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pr_state(pr, running_branches, waiting_branches):
    """One state per pull request, the most urgent first: conflicting, red, running, waiting, green, no_ci."""
    if pr.get("mergeable") == "CONFLICTING":
        return "conflicting"
    roll = (pr.get("rollup") or "").upper()
    if roll in ("FAILURE", "ERROR"):
        return "red"
    key = (pr.get("repo"), pr.get("branch"))
    if key in running_branches:
        return "running"
    if key in waiting_branches or roll in ("PENDING", "EXPECTED"):
        return "waiting"
    if roll == "SUCCESS":
        return "green"
    return "no_ci"


# ---- reading GitHub -----------------------------------------------------------------------------------------------
# The transport, the rate limit and the repository list live in ghcore.py (the one door); the old names stay importable.
from fieldkit.github import ghcore, replaced  # noqa: E402
from fieldkit.github.ghcore import Stop, rate  # noqa: E402


def read_repo(gh, full, since, want_recent, cool=lambda: None):
    """-> the facts of one repo: jobs by state (with the runner OS), the branches that have runs, recent finished runs."""
    cool()
    out = {"repo": full, "jobs": [], "branches": [], "recent": []}
    seen = set()
    for status in ("in_progress", "queued"):
        d, _ = gh.json("api", f"repos/{full}/actions/runs?status={status}&per_page=100")
        for run in (d or {}).get("workflow_runs") or []:
            if run.get("id") in seen:
                continue
            seen.add(run.get("id"))
            out["branches"].append([run.get("head_branch"), status])
            for j in ghcore.run_jobs(gh, full, run["id"], run.get("run_attempt") or 1) or []:
                out["jobs"].append({"os": runner_os(j.get("labels")), "status": j.get("status"),
                                    "created": ts(j.get("created_at")), "started": ts(j.get("started_at")),
                                    "completed": ts(j.get("completed_at")), "run": run.get("name") or "", "run_id": run.get("id"),
                                    "runner": bool(j.get("runner_name") or j.get("runner_id"))})
    if want_recent:
        d, _ = gh.json("api", "-X", "GET", f"repos/{full}/actions/runs", "-f", f"created=>={iso(since)}",
                       "-f", "per_page=100")
        for run in replaced.mark((d or {}).get("workflow_runs"), replaced.api_jobs(gh, full)):      # G19.235
            if run.get("status") == "completed":
                out["recent"].append({"name": run.get("name") or "", "branch": run.get("head_branch"),
                                      "event": run.get("event"), "conclusion": run.get("conclusion"),
                                      "created": ts(run.get("created_at")), "updated": ts(run.get("updated_at"))})
    return out


PR_QUERY = ("query($q:String!,$m:String!,$after:String){"
            "open:search(query:$q,type:ISSUE,first:100,after:$after){issueCount pageInfo{hasNextPage endCursor} "
            "nodes{... on PullRequest{number title isDraft mergeable headRefName repository{nameWithOwner} "
            "commits(last:1){nodes{commit{committedDate statusCheckRollup{state}}}}}}} "
            "merged:search(query:$m,type:ISSUE,first:1){issueCount}}")


def read_prs(gh, scope, since, pages=5):
    """-> (open PR rows, merged count in the window). scope is `user:NAME` or `repo:O/N`."""
    items, merged, after = [], 0, None
    for _ in range(pages):
        args = ["api", "graphql", "-f", f"query={PR_QUERY}", "-f", f"q=is:pr is:open archived:false {scope}",
                "-f", f"m=is:pr is:merged merged:>={iso(since)} {scope}"]
        if after:
            args += ["-f", f"after={after}"]
        d, _ = gh.json(*args)
        data = ((d or {}).get("data") or {})
        o = data.get("open") or {}
        merged = (data.get("merged") or {}).get("issueCount", merged)
        for n in o.get("nodes") or []:
            if not n:
                continue
            c = ((n.get("commits") or {}).get("nodes") or [{}])[0].get("commit") or {}
            items.append({"repo": (n.get("repository") or {}).get("nameWithOwner"), "number": n.get("number"),
                          "title": (n.get("title") or "")[:60], "branch": n.get("headRefName"),
                          "mergeable": n.get("mergeable"), "draft": bool(n.get("isDraft")),
                          "rollup": (c.get("statusCheckRollup") or {}).get("state"),
                          "pushed": ts(c.get("committedDate"))})
        pi = o.get("pageInfo") or {}
        if not pi.get("hasNextPage"):
            break
        after = pi.get("endCursor")
    return items, merged


# ---- the answer ---------------------------------------------------------------------------------------------------
PEAK_WINDOW_S = 900


def peak_at_once(jobs, now, window=PEAK_WINDOW_S):
    """-> the most jobs that ran at the same moment in the last `window` seconds, from their start and end times.
    A count taken at one instant misses short jobs (median 64 s on 2026-12-13): fk gh said 16 busy while the start/end
    times showed 40 at once, the whole account, with 217 waiting. Only jobs of the runs read are seen: a floor."""
    lo = now - window
    edges = []
    for j in jobs:
        s = j.get("started")
        if not s or j.get("status") == "queued":
            continue
        e = j.get("completed") or now
        if e < lo or e <= s:
            continue
        edges += [(max(s, lo), 1), (e, -1)]
    best = cur = 0
    for _, d in sorted(edges, key=lambda x: (x[0], x[1])):
        cur += d
        best = max(best, cur)
    return best


def build(reads, prs, merged, limits, now, rate_info, calls, owner, scope_repos=None):
    cfg = config()
    run = {k: 0 for k in list(OS_NAMES) + ["self-hosted", "other"]}
    wait = dict(run)
    oldest = {}
    dur = {}
    per_repo = {}
    running_b, waiting_b = set(), set()
    failed, cancelled, red_main = [], [], {}
    for r in reads:
        pr_ = per_repo.setdefault(r["repo"], {"running": 0, "waiting": 0})
        for b, st in r["branches"]:
            (running_b if st == "in_progress" else waiting_b).add((r["repo"], b))
        for j in r["jobs"]:
            o = j["os"]
            # G14.97: GitHub marks a job in_progress before a computer takes it; busy = in_progress AND a runner holds it.
            # An in_progress job with no runner is still waiting (2026-12-13: 16 "busy" shown, 1 really ran).
            if j["status"] == "in_progress" and j.get("runner", True):
                run[o] += 1
                pr_["running"] += 1
            elif j["status"] in ("queued", "waiting", "pending", "requested", "in_progress"):
                wait[o] += 1
                pr_["waiting"] += 1
                if j["created"]:
                    oldest[o] = max(oldest.get(o, 0), now - j["created"])
            elif j["status"] == "completed" and j["started"] and j["completed"] and j["completed"] >= j["started"]:
                dur.setdefault(o, []).append(j["completed"] - j["started"])
        for x in r["recent"]:
            row = {"repo": r["repo"], "workflow": x["name"], "branch": x["branch"]}
            if x["conclusion"] == "cancelled":
                cancelled.append(row)
            elif x["conclusion"] in ("failure", "timed_out"):
                failed.append(row)
            # a run a newer push replaced (cancelled) says nothing about main: the last run that finished does
            if x["branch"] in ("main", "master") and x["event"] == "push" and x["conclusion"] in FINISHED:
                k = (r["repo"], x["name"])
                if k not in red_main or x["created"] > red_main[k][0]:
                    red_main[k] = (x["created"], x["conclusion"])
    total = (limits or {}).get("total")       # the account total: limits.yaml, or the caller's own
    busy_all = sum(run.values())
    total_free = max(0, total - busy_all) if total else None
    peak = peak_at_once([j for r in reads for j in r["jobs"]], now)
    runners = {}
    for o in OS_NAMES:
        lim = limits.get(o)
        avg = sum(dur[o]) / len(dur[o]) if dur.get(o) else None
        eta = round(wait[o] * avg / max(1, lim) / 60) if (wait[o] and avg and lim) else None
        free = max(0, (lim or 0) - run[o])
        if total_free is not None:
            free = min(free, total_free)          # one total for the account: a system cannot be freer than the account
        runners[o] = {"limit": lim, "busy": run[o], "free": free, "waiting": wait[o],
                      "oldest_wait_min": round(oldest.get(o, 0) / 60) if wait[o] else 0, "eta_min": eta}
    for o in ("self-hosted", "other"):
        if run[o] or wait[o]:
            runners[o] = {"limit": None, "busy": run[o], "free": None, "waiting": wait[o],
                          "oldest_wait_min": round(oldest.get(o, 0) / 60) if wait[o] else 0, "eta_min": None}
    pr_counts = {k: 0 for k in PR_STATES}
    by_repo = {}
    items = []
    for p in prs:
        st = pr_state(p, running_b, waiting_b)
        pr_counts[st] += 1
        c = by_repo.setdefault(p["repo"], {"open": 0, **{k: 0 for k in PR_STATES}})
        c["open"] += 1
        c[st] += 1
        items.append({"repo": p["repo"], "number": p["number"], "title": p["title"], "state": st,
                      "draft": bool(p.get("draft")), "pushed": p.get("pushed")})
    red = sorted({k[0] for k, v in red_main.items() if v[1] in ("failure", "timed_out")})
    res = {"owner": owner, "at": iso(now), "read_at": now, "repos_read": len(reads), "repos_filter": scope_repos or [],
           "runners": runners, "per_repo": per_repo,
           "account": {"total": total, "busy": busy_all, "free": total_free, "peak_15m": peak},
           "prs": {"open": len(prs), **pr_counts, "by_repo": by_repo, "items": items},
           "recent": {"hours": 1, "merged": merged, "failed": len(failed), "cancelled": len(cancelled),
                      "cancelled_rows": cancelled[:10], "failed_rows": failed[:10], "red_main": red},
           "estimate_note": "ETA is an estimate from the durations of jobs seen finishing in the runs read",
           "api": {"calls": calls, **rate_info}}
    res["verdict"] = verdict(res, cfg)
    return res


FINISHED = ("success", "failure", "timed_out")


def verdict(res, cfg=None):
    """One line for a person or a small model: the most important fact first. A wait is never called a failure."""
    run_t = sum(r["busy"] for r in res["runners"].values())
    wait_t = sum(r["waiting"] for r in res["runners"].values())
    if res["recent"]["red_main"]:
        names = ", ".join(x.split("/")[-1] for x in res["recent"]["red_main"][:3])
        return f"RED: main of {names} is red (its latest run failed)"
    acc = res.get("account") or {}
    total, peak = acc.get("total"), acc.get("peak_15m") or 0
    if wait_t and total and max(run_t, peak) * 100 >= total * FULL_PCT:
        return (f"FULL: the account's {total} GitHub computers are in use (up to {max(run_t, peak)} at once in the "
                f"last 15 min); {wait_t} job{'s' if wait_t != 1 else ''} wait their turn; nothing is broken, but "
                "merges are slow until this queue is empty (fk gh runs shows who holds the computers)")
    oldest = max([r.get("oldest_wait_min", 0) for r in res["runners"].values()] or [0])
    if wait_t and total and oldest >= STALL_MIN and max(run_t, peak) < total // 2:
        return (f"STALL: {wait_t} jobs wait up to {oldest} min while at most {max(run_t, peak)} of {total} computers "
                f"ran in the last 15 min (a stall is a wait of {STALL_MIN} min or more): GitHub or the runners may be "
                "holding them back; check the runner list (fk gh runs) and githubstatus.com")
    full = [OS_NAMES[o] for o, r in res["runners"].items() if o in OS_NAMES and r["limit"] and r["free"] == 0
            and r["waiting"] > 0]
    if full:
        return (f"BUSY: every {' and '.join(full)} runner is in use, {wait_t} job{'s' if wait_t != 1 else ''} "
                f"wait{'s' if wait_t == 1 else ''}; nothing is broken")
    if wait_t:
        return f"WAITING: {run_t} running, {wait_t} waiting for a computer; nothing is broken"
    if run_t or res["prs"]["open"]:
        return f"OK: {run_t} job{'s' if run_t != 1 else ''} running, none waiting, {res['prs']['open']} open pull requests"
    return "IDLE: nothing is running or waiting"


def snapshot(owner=None, repos=None, gh=None, now=None, limits=None, cool=lambda: None, reads_out=None):
    """-> the answer dict. Raises Stop with a plain reason (not logged in, rate limit low)."""
    gh = gh or ghcore.reader()
    now = now or time.time()
    cfg = config()
    limits = limits or {**cfg["limits"], "total": cfg.get("account_total")}
    r0 = rate(gh)
    ghcore.guard(r0)
    since = now - 3600
    login, names, scope = ghcore.reachable(gh, owner, repos)
    owner = owner or (repos[0].split("/")[0] if repos and len(repos) == 1 else login)
    work = [(x["nameWithOwner"], repos is not None or (ts(x.get("pushedAt")) or 0) >= since) for x in names]
    with ThreadPoolExecutor(max_workers=READERS) as pool:
        futs = [pool.submit(read_repo, gh, full, since, want, cool) for full, want in work]
        pr_fut = pool.submit(read_prs, gh, scope, since)
        reads = [f.result() for f in futs]
        prs, merged = pr_fut.result()
    if reads_out is not None:
        reads_out.extend(reads)
    listed = {x["nameWithOwner"] for x in names}
    prs = [p for p in prs if not listed or p["repo"] in listed]      # a collaborator's other repos are not yours
    try:
        r1 = rate(gh)
    except Stop:
        r1 = r0
    ghcore.note_rate(r1, now)
    info = {"core_remaining": r1["core_remaining"], "core_limit": r1["core_limit"],
            "graphql_remaining": r1["graphql_remaining"], "free_304": gh.free if hasattr(gh, "free") else 0,
            "transport": getattr(gh, "kind", "gh")}
    res = build(reads, prs, merged, limits, now, info, gh.calls, owner or "", repos)
    res["cache"] = actions_cache(gh, cache_repos(res.get("per_repo") or {}))
    return res


def cache_repos(per_repo, n=3):
    """The repositories whose cache line is shown: the busiest first (running + waiting jobs), never the first by name
    (12 Dec: three idle repos were shown and the 10 GB one was left out)."""
    return sorted(per_repo, key=lambda r: (-(per_repo[r].get("running", 0) + per_repo[r].get("waiting", 0)), r))[:n]


def actions_cache(gh, repos):
    """The Actions cache of the repositories that ran jobs: GitHub evicts past 10 GB, so a full cache slows every run
    (2026-12-12: 10.8 GB). A repeat read is a free 304; a repository that cannot be read is left out."""
    from fieldkit.github import ghcache
    out = []
    for r in repos:
        try:
            s = ghcache.summary(ghcache.read(gh, r))
        except Exception:  # noqa: BLE001 - the sitrep never fails on the cache line
            continue
        out.append({"repo": r, "bytes": s["bytes"], "limit_bytes": s["limit_bytes"], "over": s["over"],
                    "entries": s["entries"], "pr_scope_bytes": s["pr_scope_bytes"]})
    return out


# ---- cache --------------------------------------------------------------------------------------------------------
def cache_file(owner, repos):
    from fieldkit.core import settings
    base = Path(os.environ.get("FIELDKIT_GHNOW_DIR") or (Path(settings.state_root()) / "state" / "ghnow"))
    key = hashlib.sha1(f"{owner}|{','.join(sorted(repos or []))}".encode()).hexdigest()[:12]
    return base / f"ghnow-{key}.json"


def cached(owner, repos, now=None, ttl=CACHE_TTL):
    try:
        d = json.loads(cache_file(owner, repos).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (now or time.time()) - d.get("read_at", 0) <= ttl:
        d["cached"] = True
        return d
    return None


def save(res, owner, repos):
    try:
        f = cache_file(owner, repos)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(res), encoding="utf-8")
    except OSError:
        pass


# ---- the page -----------------------------------------------------------------------------------------------------
def render(res, all_=False, repo=None):
    L = [f"GITHUB NOW  ({time.strftime('%H:%M', time.localtime(res['read_at']))}"
         f"{', from the last 30 s' if res.get('cached') else ''}) - {res['owner']}", "", res["verdict"], "", "Runners (slots)"]
    from fieldkit.github import kpi                      # G12.2: the KPI line of the last pass, no network
    if kpi.saved_line():
        L.insert(3, kpi.saved_line())
    acc = res.get("account") or {}
    if acc.get("total"):
        L.append(f"  {'Account':<9}{acc['busy']}/{acc['total']} busy now, {acc['free']} free; up to "
                 f"{acc.get('peak_15m', 0)} at once in the last 15 min (one total for every system)")
    for o, r in res["runners"].items():
        name = OS_NAMES.get(o, o)
        if r["limit"]:
            head = f"{r['busy']}/{r['limit']} busy, {r['free']} free"
        else:
            head = f"{r['busy']} busy"
        tail = f"{r['waiting']} waiting (oldest {r['oldest_wait_min']} min)" if r["waiting"] else "none waiting"
        eta = f" - clears in ~{r['eta_min']} min (estimate)" if r.get("eta_min") else ""
        L.append(f"  {name:<9}{head} · {tail}{eta}")
    p = res["prs"]
    L += ["", f"Pull requests: {p['open']} open - {p['running']} CI running, {p['waiting']} waiting on CI, "
              f"{p['green']} green (waiting to merge), {p['red']} red, {p['conflicting']} conflicting"
              + (f", {p['no_ci']} without CI" if p["no_ci"] else "")]
    rows = sorted(p["by_repo"].items(), key=lambda kv: -kv[1]["open"])
    for name, c in (rows if all_ or repo else rows[:5]):
        L.append(f"  {name.split('/')[-1]}: {c['open']} open, {c['running']} running, {c['waiting']} waiting, "
                 f"{c['green']} green, {c['red']} red, {c['conflicting']} conflicting")
    if repo:
        for it in [i for i in p["items"] if i["repo"] == repo][:30]:
            L.append(f"    #{it['number']} {it['state']}: {it['title']}")
    busy = {k: v for k, v in res["per_repo"].items() if v["running"] or v["waiting"]}
    L += ["", "Repos using runners"]
    shown = busy if not all_ else res["per_repo"]
    for k, v in sorted(shown.items(), key=lambda kv: -(kv[1]["running"] + kv[1]["waiting"]))[: (None if all_ or repo else 5)]:
        L.append(f"  {k.split('/')[-1]}: {v['running']} running, {v['waiting']} waiting for a computer")
    if not shown:
        L.append("  none")
    rc = res["recent"]
    L += ["", f"Last hour: {rc['merged']} pull requests merged, {rc['failed']} failed runs, {rc['cancelled']} cancelled runs"
          + (" (a cancel is worth a look)" if rc["cancelled"] else "")]
    for c in res.get("cache") or []:
        L.append(f"Actions cache {c['repo'].split('/')[-1]}: {c['bytes'] / 1024 ** 3:.1f} of "
                 f"{c['limit_bytes'] / 1024 ** 3:.0f} GB" + (" - OVER, GitHub evicts: fk gh cache" if c["over"] else ""))
    from fieldkit.github import limits
    seen = sum(r["busy"] for r in res["runners"].values())
    L += [f"WARN {w}" for w in limits.warnings(peak_seen=seen)]
    a = res["api"]
    L += ["", "GitHub lets only so many jobs run at once on this plan; the rest wait. Slow is not stuck.",
          f"({a['calls']} API calls, {a.get('free_304', 0)} answered free from the cache; "
          f"{a.get('core_remaining')} of {a.get('core_limit')} reads left this hour)",
          "NEXT: " + (f"fk gh --repo {sorted(busy, key=lambda k: -busy[k]['waiting'])[0]}" if busy and not repo
                      else "fk gh --all")]
    return "\n".join(L)


def usage():
    return ("fk gh                    the GitHub sitrep: runners used and free, the queue, pull requests, the last hour\n"
            "fk gh --repo OWNER/NAME  one repo in detail          fk gh --all   quiet repos too\n"
            "fk gh --json             everything as data          fk gh --watch 60   refresh (Ctrl+C stops)\n"
            "fk gh --limits linux=21,windows=20,macos=5   plan limits for this call (default: limits.yaml)\n"
            "fk gh --since 48h        what happened: merged per day, queue wait, main red to green, API per hour\n"
            "fk gh pr | runs | branches | log N   the detail pages (each has --help)\n"
            "fk gh limits [--measure] documented / measured / working (85 %) runner limits; the probe\n"
            "fk gh cache [prune]      the Actions cache against GitHub's 10 GB limit\n"
            "Read-only: it never cancels or restarts anything. Limits per system: fieldkit/github/limits.yaml.")


def main(argv=None):
    import argparse
    from fieldkit.core import lowprio
    argv = list(argv if argv is not None else sys.argv[1:])
    if any(x == "--since" or x.startswith("--since=") for x in argv):   # the look-back lives in ghhist.py
        from fieldkit.github import ghhist
        return ghhist.main("since", argv)
    ap = argparse.ArgumentParser(prog="fieldkit gh", add_help=False)
    ap.add_argument("owner", nargs="?")
    ap.add_argument("--repo", action="append", default=[])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--watch", nargs="?", const=60, type=int)
    ap.add_argument("--limits", default="")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a, rest = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    if a.help or rest:
        print(usage())
        print("NEXT: fk gh")
        return 0 if a.help else 2
    lowprio.lower()
    cfg = config()
    limits = parse_limits(a.limits, {**cfg["limits"], "total": cfg.get("account_total")})   # total=N works too
    repos = a.repo or None
    key_owner = a.owner or ("" if repos else "@me")

    def once():
        res = None if a.fresh else cached(key_owner, repos)
        if res is None:
            res = snapshot(a.owner, repos, limits=limits, cool=lambda: lowprio.cool_point("gh"))
            save(res, key_owner, repos)
        return res

    def show(res):
        if a.json:
            print(json.dumps(res, indent=1, ensure_ascii=False))
        else:
            print(render(res, a.all, repos[0] if repos and len(repos) == 1 else None))

    try:
        if a.watch is None:
            show(once())
            return 0
        while True:
            if not a.json and sys.stdout.isatty():
                print("-" * 40)                  # a rule between frames, never a screen wipe (TUI cookbook)
            show(once())
            time.sleep(max(5, a.watch))
    except Stop as e:
        print(e.text)
        print("NEXT: " + ("gh auth login" if "auth login" in e.text else "fk gh --help"))
        return e.code
    except KeyboardInterrupt:
        print("Stopped. Nothing was changed.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
