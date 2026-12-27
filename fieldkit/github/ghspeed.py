"""`fk gh speed`: how fast work really merges, and what holds it back (brief merges-2000-per-day, step 1).

Owner 2026-12-13: "make our goal 2000 merges per day ... find what is blocking us". This only MEASURES. Read-only,
through the one cached door (ghcore.reader). Per repository over the window: pull requests merged per day, time from
opened to merged and from green to merged, CI wall time per run, jobs running at once (the runner limit is for the
whole account, so every repository is counted together), and red runs split by cause.

The cause rules are plain code, first match wins:
    timeout    GitHub says the run or one of its jobs timed out
    flaky      the same commit and workflow also passed (another run, or a re-run)
    main red   a pull request run that failed a job by the same name as the red default branch at that moment
    own        everything else
    unknown    the default branch was red and the run's jobs were not read, so nothing tells own from main

Cheap on a long horizon: a finished run's jobs are stored once on disk. The lists of runs and merges are read first (a
finished day once); then one call reads the jobs of at most `max_jobs` new runs, and stops at `rate_floor` of the hourly
API budget. The next call goes on from there. What was not read is named.
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import median

from fieldkit.github import findings, ghcore, ghhist, limits, replaced
from fieldkit.github.ghcore import Stop
from fieldkit.github.ghnow import config, iso, ts

NM = ghhist.NM
DAY = 86400
RED = ("failure", "timed_out", "startup_failure")
CAUSES = ("own", "main_red", "timeout", "flaky", "unknown")
DEFAULTS = {"merges_per_day_goal": 2000, "max_jobs": 3000, "rate_floor": 1000}


def settings():
    plans = limits.load()["documented"]["plans_total"]      # the runner limits have one source: limits.yaml
    return {**DEFAULTS, **(config().get("speed") or {}), "free_slots": plans["free"], "pro_slots": plans["pro"]}


def windows(since, now):
    """The UTC days of the window, oldest first: (label, from, to). One query per day stays under GitHub's 1000 cap."""
    out, start = [], since - since % DAY
    while start < now:
        out.append((iso(start)[:10], max(start, since), min(start + DAY - 1, now)))
        start += DAY
    return out


def pct(xs, p):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]


def _day_file(repo, label):
    return ghcore.state_dir() / "runs" / f"{repo.replace('/', '_')}-{label}.json"


def _finished_day(f):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _keep_finished_day(f, got, b, now):
    """A UTC day that is over and whose runs all completed never changes: store it (G19.96)."""
    if b < now - 1 and all(r.get("status") == "completed" for r in got):
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(got), encoding="utf-8")
        except OSError:
            pass


def read_runs(gh, repo, days, now=None):
    out, cut, now = [], 0, now or time.time()
    for label, a, b in days:
        f = _day_file(repo, label)
        got = _finished_day(f)
        if got is None:
            got = ghhist.list_runs(gh, repo, a, pages=10, until=b)
            _keep_finished_day(f, got, b, now)
        cut += len(got) >= 1000
        out += got
    return list({r["id"]: r for r in out}.values()), cut       # a run is counted once, whatever the pages say


MERGED = ("query($q:String!,$after:String){search(query:$q,type:ISSUE,first:100,after:$after){issueCount pageInfo{"
          "hasNextPage endCursor} nodes{... on PullRequest{number createdAt mergedAt headRefOid}}}}")


def _merged_page(gh, repo, a, b, after):
    """-> (how many there are, the merged pull requests of one page, the next page or None); None when it failed."""
    d, _why = gh.json("api", "graphql", "-f", f"query={MERGED}",
                      "-f", f"q=repo:{repo} is:pr is:merged merged:{iso(a)}..{iso(b)}", *after)
    s = ((d or {}).get("data") or {}).get("search")
    if s is None:
        return None
    page = s.get("pageInfo") or {}
    return (s.get("issueCount") or 0,
            [{"number": n.get("number"), "created": ts(n.get("createdAt")), "merged": ts(n.get("mergedAt")),
              "sha": n.get("headRefOid")} for n in s.get("nodes") or [] if n and n.get("mergedAt")],
            ["-f", f"after={page.get('endCursor')}"] if page.get("hasNextPage") else None)


def read_merged(gh, repo, a, b):
    """-> (merged pull requests from `a` to `b`, spans that could not be read). One question for a quiet repository:
    a question for each day made 300 of them for 20 repositories and took over two minutes. Only a span with more than
    GitHub lists (1000) is halved."""
    out, after = [], []
    while after is not None:
        got = _merged_page(gh, repo, a, b, after)
        if got is None:
            return out, 1
        count, found, after = got
        if count > 1000 and b - a > 3600:
            mid = int(a + b) // 2
            one, two = read_merged(gh, repo, a, mid), read_merged(gh, repo, mid + 1, b)
            return one[0] + two[0], one[1] + two[1]
        out += found
    return out, 0


def default_branch(gh, repo):
    d, _ = gh.json("api", f"repos/{repo}")
    return (d or {}).get("default_branch") or "main"


def on_disk(run):
    return (ghcore.state_dir() / "jobs" / f"{run['id']}-{run['attempt']}.json").is_file()


def read_jobs(gh, runs, budget, seconds=20):
    """-> {run id: jobs}. Stored runs are free; at most `budget` others are asked for, newest first, and none is begun
    after `seconds` (a run started again with 290 jobs takes 50 s): the next call goes on."""
    done = sorted((r for r in runs if r["status"] == "completed" and r["conclusion"] != "skipped"),
                  key=lambda r: -(r["created"] or 0))
    want, new = [], 0
    for r in done:
        if on_disk(r):
            want.append(r)
        elif new < budget:
            want.append(r)
            new += 1
    until = time.monotonic() + seconds
    with ThreadPoolExecutor(max_workers=ghcore.READERS) as pool:
        got = list(pool.map(lambda r: ghhist.jobs_of(gh, r) if on_disk(r) or time.monotonic() < until else None, want))
    return {r["id"]: j for r, j in zip(want, got) if j is not None}, len(done)


def failed_names(jobs):
    return {j.get("name") for j in jobs or [] if j.get("conclusion") in ("failure", "timed_out")}


def red_main(runs, branch):
    """-> [(from, to, workflow, run id)]: the time each workflow of the default branch stood red (to None = still)."""
    flows = {}
    for r in runs:
        if (r["branch"] == branch and r["event"] == "push" and r["status"] == "completed"
                and r["conclusion"] in ("success", *RED)):
            flows.setdefault(r["workflow"], []).append(r)
    spells = []
    for wf, rs in flows.items():
        bad = None
        for r in sorted(rs, key=lambda r: r["updated"] or r["created"] or 0):
            at = r["updated"] or r["created"]
            if r["conclusion"] in RED:
                if bad:
                    spells.append((bad[0], at, wf, bad[1]))
                bad = (at, r["id"])
            elif bad:
                spells.append((bad[0], at, wf, bad[1]))
                bad = None
        if bad:
            spells.append((bad[0], None, wf, bad[1]))
    return spells


def is_red(r):
    """A failed run, or a pass that needed a re-run (the list shows only the last attempt: the red one is hidden)."""
    return r["conclusion"] in RED or (r["conclusion"] == "success" and r["attempt"] > 1)


def cause(r, jobs, spells, passed):
    mine = jobs.get(r["id"])
    if r["conclusion"] == "timed_out" or any(j.get("conclusion") == "timed_out" for j in mine or []):
        return "timeout"
    if (r["conclusion"] == "success" and r["attempt"] > 1) or (r["sha"] and (r["sha"], r["workflow"]) in passed):
        return "flaky"
    if r["event"] != "pull_request":
        return "own"
    at = r["created"] or 0
    live = [s for s in spells if s[2] == r["workflow"] and s[0] <= at and (s[1] is None or at < s[1])]
    if not live:
        return "own"
    if mine is None or any(jobs.get(s[3]) is None for s in live):
        return "unknown"
    names = failed_names(mine)
    return "main_red" if any(names & failed_names(jobs[s[3]]) for s in live) else "own"


def slots(intervals, since, now, free, pro=None):
    """Jobs running at once, from (start, end) pairs: peak, time-weighted mean, minutes at the Free and Pro limits."""
    edges = []
    for a, b in intervals:
        a, b = max(a, since), min(b, now)
        if b > a:
            edges += [(a, 1), (b, -1)]
    edges.sort()                                            # an end sorts before a start at the same second
    n = peak = 0
    busy = at_free = over = at_pro = 0.0
    last = since
    for t, step in edges:
        busy += n * (t - last)
        at_free += (t - last) if n >= free else 0
        over += (t - last) if n > free else 0
        at_pro += (t - last) if pro and n >= pro else 0
        n, last = n + step, t
        peak = max(peak, n)
    return {"peak": peak, "mean": round(busy / max(now - since, 1), 1), "job_minutes": round(busy / 60),
            "at_free_min": round(at_free / 60), "over_free_min": round(over / 60), "at_pro_min": round(at_pro / 60)}


def never_ran(j):
    """A job cancelled while it still waited: GitHub gives it start = created and end = the cancel, but no runner."""
    return j.get("conclusion") == "cancelled" and (j.get("started") or 0) - (j.get("created") or 0) < 1


def intervals(jobs_by_run):
    return [(j["started"], j["completed"]) for jobs in jobs_by_run.values() for j in jobs
            if j.get("os") != "self-hosted" and j.get("conclusion") != "skipped" and not never_ran(j) and j.get("started")
            and j.get("completed") and j["completed"] > j["started"]]


def repo_report(repo, days, runs, merged, jobs, branch, now):
    spells = red_main(runs, branch)
    passed = {(r["sha"], r["workflow"]) for r in runs if r["conclusion"] == "success"}
    judged = [r for r in runs if r["status"] == "completed" and r["conclusion"] in ("success", *RED)]
    per_day = {label: sum(1 for p in merged if a <= p["merged"] <= b) for label, a, b in days}
    green = {}
    for r in runs:
        if r["event"] == "pull_request" and r["conclusion"] == "success" and r["updated"]:
            green[r["sha"]] = max(green.get(r["sha"], 0), r["updated"])
    opened = [p["merged"] - p["created"] for p in merged if p["created"]]
    waited = [p["merged"] - green[p["sha"]] for p in merged if p["sha"] in green and p["merged"] >= green[p["sha"]]]
    by_event = {}
    kind = lambda r: ("main" if r["branch"] == branch else "push") if r["event"] == "push" else (
        r["event"] if r["event"] == "pull_request" else "other")
    for ev in ("pull_request", "main", "push", "other"):
        rs = [r for r in judged if kind(r) == ev]
        if not rs:
            continue
        wall = [r["updated"] - r["started"] for r in rs if r["attempt"] == 1 and r["updated"] and r["started"]]
        causes = dict.fromkeys(CAUSES, 0)
        for r in rs:
            if is_red(r):
                causes[cause(r, jobs, spells, passed)] += 1
        red = sum(causes.values())
        by_event[ev] = {"runs": len(rs), "red": red, "red_share": round(red / len(rs), 3), "causes": causes,
                        "wall_median_s": median(wall) if wall else None, "wall_p90_s": pct(wall, 0.9)}
    since = days[0][1]
    red_min = []                                           # minutes the default branch was red, any workflow (union)
    for a, b, _wf, _id in sorted(spells, key=lambda s: s[0]):
        b = b or now
        if red_min and a <= red_min[-1][1]:
            red_min[-1][1] = max(red_min[-1][1], b)
        else:
            red_min.append([a, b])
    mine = {r["id"]: jobs[r["id"]] for r in runs if r["id"] in jobs}
    full = [n for label, n in per_day.items()][1:-1] or list(per_day.values())    # the edge days are part days
    return {"repo": repo, "merged": len(merged), "per_day": per_day, "best_day": max(per_day.values(), default=0),
            "mean_per_day": round(sum(full) / len(full), 1) if full else 0,
            "open_to_merge_median_s": median(opened) if opened else None, "open_to_merge_p90_s": pct(opened, 0.9),
            "green_to_merge_median_s": median(waited) if waited else None, "green_to_merge_p90_s": pct(waited, 0.9),
            "green_known": len(waited), "events": by_event,
            "main_red_minutes": round(sum(b - max(a, since) for a, b in red_min if b > since) / 60),
            "main_red_open_min": max((int((now - a) // 60) for a, b, _wf, _id in spells if b is None), default=0),
            "slots": slots(intervals(mine), since, now, settings()["free_slots"], settings()["pro_slots"])}


def read_repos(gh, listed, days, since, now, named):
    """-> ({repo: (runs, merged)}, cut run days, cut merge spans), for the named or the lately pushed repositories."""
    data, cut_runs, cut_merged = {}, 0, 0
    for repo in [r["nameWithOwner"] for r in listed if named or (ts(r.get("pushedAt")) or now) >= since]:
        runs, c = read_runs(gh, repo, days)
        runs = replaced.mark(runs, replaced.api_jobs(gh, repo))     # G19.235
        merged, m = read_merged(gh, repo, since, now)
        if runs or merged:
            data[repo] = (runs, merged)
        cut_runs, cut_merged = cut_runs + c, cut_merged + m
    return data, cut_runs, cut_merged


def speed(owner=None, repos=None, since_s=14 * DAY, gh=None, now=None, max_jobs=None):
    gh = gh or ghcore.reader()
    now = now or time.time()
    cfg = settings()
    r0 = ghcore.rate(gh)
    ghcore.guard(r0)
    login, listed, _scope = ghcore.reachable(gh, owner, repos)
    since = now - since_s
    days = windows(since, now)
    branch = {r["nameWithOwner"]: r["defaultBranchRef"]["name"] for r in listed if r.get("defaultBranchRef")}
    data, cut_runs, cut_merged = read_repos(gh, listed, days, since, now, repos)
    budget = cfg["max_jobs"] if max_jobs is None else max_jobs
    left = ghcore.rate(gh)["core_remaining"]
    if left is not None:
        budget = min(budget, max(0, left - cfg["rate_floor"]))
    every = [r for runs, _ in data.values() for r in runs]
    jobs, finished = read_jobs(gh, every, budget)
    reports = [repo_report(repo, days, runs, merged, jobs, branch.get(repo) or default_branch(gh, repo), now)
               for repo, (runs, merged) in data.items()]
    reports.sort(key=lambda r: -r["merged"])
    account = slots(intervals(jobs), since, now, cfg["free_slots"], cfg["pro_slots"])
    me, _ = gh.json("api", "user")
    plan = ((me or {}).get("plan") or {}).get("name")
    today = days[-1][0]
    return {"read_at": now, "since_s": since_s, "owner": owner or login, "goal": cfg["merges_per_day_goal"],
            "today": today, "merged_today": sum(r["per_day"].get(today, 0) for r in reports),
            "repos": reports, "account_slots": account,
            "limit": {"plan_from_api": plan or NM, "free": cfg["free_slots"], "pro": cfg["pro_slots"]},
            "coverage": {"runs_finished": finished, "runs_with_jobs_read": len(jobs),
                         "days_with_cut_run_lists": cut_runs, "days_with_cut_merge_lists": cut_merged},
            "api": {"calls": gh.calls, "free_304": getattr(gh, "free", 0)}}


def limit_line(res):
    s, lim = res["account_slots"], res["limit"]
    if s["peak"] > lim["free"]:
        seen = (f"peak {s['peak']} hosted jobs at once, above the Free limit of {lim['free']} for {s['over_free_min']} "
                f"min: the limit is at least {s['peak']}; {s['at_pro_min']} min at the Pro limit of {lim['pro']}")
    else:
        seen = (f"peak {s['peak']} hosted jobs at once ({s['at_free_min']} min at {lim['free']}): never above the Free "
                f"limit of {lim['free']}")
    return f"Runner limit: {seen}. Plan name from the API: {lim['plan_from_api']}."


def blocker(res):
    total = dict.fromkeys(CAUSES, 0)
    for r in res["repos"]:
        for e in r["events"].values():
            for k, v in e["causes"].items():
                total[k] += v
    runs = sum(e["runs"] for r in res["repos"] for e in r["events"].values())
    if not runs or not sum(total.values()):
        return "no red runs in the window"
    worst = max(total, key=total.get)
    return f"red runs {sum(total.values())}/{runs}, most from {worst.replace('_', ' ')} ({total[worst]})"


def render(res):
    h = ghhist.human
    days = round(res["since_s"] / DAY)
    L = [f"merges today {res['merged_today']} / goal {res['goal']}, top blocker: {blocker(res)}",
         f"GitHub speed, {res['owner']}, last {days} days (days are UTC; today is not over)"]
    for r in res["repos"]:
        L += ["", f"{r['repo']}: {r['merged']} merged, {r['mean_per_day']}/day on whole days, best {r['best_day']}",
              "  per day   " + " ".join(str(v) for v in r["per_day"].values()),
              f"  opened to merged  median {h(r['open_to_merge_median_s'])}, 9 in 10 within {h(r['open_to_merge_p90_s'])}",
              f"  green to merged   median {h(r['green_to_merge_median_s'])}, 9 in 10 within "
              f"{h(r['green_to_merge_p90_s'])} ({r['green_known']} of {r['merged']} known)"]
        for ev, e in r["events"].items():
            split = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in e["causes"].items() if v) or "none"
            L.append(f"  CI {ev}: {e['runs']} runs, {round(100 * e['red_share'])}% red ({split}); wall median "
                     f"{h(e['wall_median_s'])}, 9 in 10 within {h(e['wall_p90_s'])}")
        s = r["slots"]
        L.append(f"  slots     peak {s['peak']}, mean {s['mean']}, {s['job_minutes']} job-minutes; default branch red "
                 f"{r['main_red_minutes']} min")
    a, c = res["account_slots"], res["coverage"]
    L += ["", f"All repositories together: peak {a['peak']}, mean {a['mean']} jobs at once.", limit_line(res),
          f"Jobs read for {c['runs_with_jobs_read']} of {c['runs_finished']} finished runs."]
    if c["runs_with_jobs_read"] < c["runs_finished"]:
        L.append("Slot numbers are a floor until the rest are read: each time this command runs it reads some more.")
    if c["days_with_cut_run_lists"] or c["days_with_cut_merge_lists"]:
        L.append("GitHub lists at most 1000 per query: some days are cut, those counts are a floor.")
    L.append("NEXT: fk gh speed --json")
    return "\n".join(L)


def usage():
    return ("fk gh speed [--since 14d]   merges per day, PR queue time, CI wall, slots in use, red runs by cause\n"
            "  --repo OWNER/NAME   one repo (the slot numbers then cover only it)    --owner NAME    --json\n"
            "  --max-jobs N        new runs whose jobs one call reads (default ghnow.yaml speed.max_jobs)\n"
            "Read-only. Examples: fk gh speed     fk gh speed --since 7d --repo acme/App")


def main(argv=None):
    import argparse
    from fieldkit.core import lowprio
    ap = argparse.ArgumentParser(prog="fieldkit gh speed", add_help=False)
    ap.add_argument("--repo", action="append", default=[])
    ap.add_argument("--owner")
    ap.add_argument("--since", default="14d")
    ap.add_argument("--max-jobs", type=int)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a, rest = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    since_s = ghhist.parse_since(a.since)
    if a.help or rest or since_s is None:
        print(usage())
        print("NEXT: fk gh speed")
        return 0 if a.help else 2
    lowprio.lower()
    try:
        res = speed(a.owner, a.repo or None, since_s, max_jobs=a.max_jobs)
        findings.log_sample(res)                          # G12.10: no measurement is lost
    except Stop as e:
        print(e.text)
        print("NEXT: " + ("gh auth login" if "auth login" in e.text else "fk gh speed --help"))
        return e.code
    print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else render(res))
    return 0
