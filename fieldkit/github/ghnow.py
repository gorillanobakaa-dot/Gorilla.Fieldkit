"""`fieldkit gh` (alias `fk gh`, `fk ci now`): a GitHub sitrep - what runs, what waits, what is free, right now.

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

HERE = Path(__file__).parent
CACHE_TTL = 30
READERS = 4
OS_NAMES = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
RATE_FLOOR = 100                      # fewer REST calls left than this: say so and stop, never retry in a loop
PR_STATES = ("conflicting", "red", "running", "waiting", "green", "no_ci")


# ---- data ---------------------------------------------------------------------------------------------------------
def config():
    import yaml
    return yaml.safe_load((HERE / "ghnow.yaml").read_text(encoding="utf-8"))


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
def gh_command():
    """The gh program: `gh`, or FIELDKIT_GH (a path, or a JSON list) - how a test points it at a fake."""
    v = os.environ.get("FIELDKIT_GH", "").strip()
    if v.startswith("["):
        try:
            return [str(x) for x in json.loads(v)]
        except ValueError:
            pass
    return [v] if v else ["gh"]


class Reader:
    """The only door to `gh`: counts calls, returns (returncode, text). A missing gh is returncode 127."""

    def __init__(self, run=None):
        if run is None:
            from fieldkit import proc
            run = proc.run
        self._run = run
        self.calls = 0
        self._lock = threading.Lock()

    def __call__(self, *args):
        with self._lock:
            self.calls += 1
        try:
            r = self._run([*gh_command(), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        except FileNotFoundError:
            return 127, "gh is not installed"
        except Exception as e:                        # a timeout or a broken pipe: one plain reason, no traceback
            return 1, f"gh did not answer ({type(e).__name__})"
        return r.returncode, (r.stdout if r.returncode == 0 else (r.stderr or r.stdout or ""))

    def json(self, *args):
        rc, out = self(*args)
        if rc != 0:
            return None, out
        try:
            return json.loads(out or "null"), ""
        except ValueError:
            return None, "gh gave an answer that is not JSON"


class Stop(Exception):
    """A plain reason to stop, with the exit code."""

    def __init__(self, text, code=1):
        super().__init__(text)
        self.text, self.code = text, code


def rate(gh):
    d, why = gh.json("api", "rate_limit")
    if d is None:
        low = why.lower()
        if "not installed" in low:
            raise Stop("gh (GitHub's command line tool) is not installed. Get it at https://cli.github.com, "
                       "then run: gh auth login")
        if any(w in low for w in ("auth login", "authentication", "401", "not logged", "gh_token")):
            raise Stop("GitHub is not logged in. Run: gh auth login")
        raise Stop("GitHub did not answer: " + (why.strip().splitlines() or ["no reason given"])[0][:140])
    core = (d.get("resources") or {}).get("core") or d.get("rate") or {}
    gql = (d.get("resources") or {}).get("graphql") or {}
    return {"core_remaining": core.get("remaining"), "core_limit": core.get("limit"), "reset": core.get("reset"),
            "graphql_remaining": gql.get("remaining")}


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
            jd, _ = gh.json("api", f"repos/{full}/actions/runs/{run['id']}/jobs?per_page=100&filter=latest")
            for j in (jd or {}).get("jobs") or []:
                out["jobs"].append({"os": runner_os(j.get("labels")), "status": j.get("status"),
                                    "created": ts(j.get("created_at")), "started": ts(j.get("started_at")),
                                    "completed": ts(j.get("completed_at")), "run": run.get("name") or ""})
    if want_recent:
        d, _ = gh.json("api", "-X", "GET", f"repos/{full}/actions/runs", "-f", f"created=>={iso(since)}",
                       "-f", "per_page=100")
        for run in (d or {}).get("workflow_runs") or []:
            if run.get("status") == "completed":
                out["recent"].append({"name": run.get("name") or "", "branch": run.get("head_branch"),
                                      "event": run.get("event"), "conclusion": run.get("conclusion"),
                                      "created": ts(run.get("created_at")), "updated": ts(run.get("updated_at"))})
    return out


PR_QUERY = ("query($q:String!,$m:String!,$after:String){"
            "open:search(query:$q,type:ISSUE,first:100,after:$after){issueCount pageInfo{hasNextPage endCursor} "
            "nodes{... on PullRequest{number title isDraft mergeable headRefName repository{nameWithOwner} "
            "commits(last:1){nodes{commit{statusCheckRollup{state}}}}}}} "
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
                          "rollup": (c.get("statusCheckRollup") or {}).get("state")})
        pi = o.get("pageInfo") or {}
        if not pi.get("hasNextPage"):
            break
        after = pi.get("endCursor")
    return items, merged


# ---- the answer ---------------------------------------------------------------------------------------------------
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
            if j["status"] == "in_progress":
                run[o] += 1
                pr_["running"] += 1
            elif j["status"] in ("queued", "waiting", "pending", "requested"):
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
            if x["branch"] in ("main", "master") and x["event"] == "push":
                k = (r["repo"], x["name"])
                if k not in red_main or x["created"] > red_main[k][0]:
                    red_main[k] = (x["created"], x["conclusion"])
    runners = {}
    for o in OS_NAMES:
        lim = limits.get(o)
        avg = sum(dur[o]) / len(dur[o]) if dur.get(o) else None
        eta = round(wait[o] * avg / max(1, lim) / 60) if (wait[o] and avg and lim) else None
        runners[o] = {"limit": lim, "busy": run[o], "free": max(0, (lim or 0) - run[o]), "waiting": wait[o],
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
        items.append({"repo": p["repo"], "number": p["number"], "title": p["title"], "state": st})
    red = sorted({k[0] for k, v in red_main.items() if v[1] in ("failure", "timed_out")})
    res = {"owner": owner, "at": iso(now), "read_at": now, "repos_read": len(reads), "repos_filter": scope_repos or [],
           "runners": runners, "per_repo": per_repo,
           "prs": {"open": len(prs), **pr_counts, "by_repo": by_repo, "items": items},
           "recent": {"hours": 1, "merged": merged, "failed": len(failed), "cancelled": len(cancelled),
                      "cancelled_rows": cancelled[:10], "failed_rows": failed[:10], "red_main": red},
           "estimate_note": "ETA is an estimate from the durations of jobs seen finishing in the runs read",
           "api": {"calls": calls, **rate_info}}
    res["verdict"] = verdict(res, cfg)
    return res


def verdict(res, cfg=None):
    """One line for a person or a small model: the most important fact first. A wait is never called a failure."""
    run_t = sum(r["busy"] for r in res["runners"].values())
    wait_t = sum(r["waiting"] for r in res["runners"].values())
    if res["recent"]["red_main"]:
        names = ", ".join(x.split("/")[-1] for x in res["recent"]["red_main"][:3])
        return f"RED: main of {names} is red (its latest run failed)"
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


def snapshot(owner=None, repos=None, gh=None, now=None, limits=None, cool=lambda: None):
    """-> the answer dict. Raises Stop with a plain reason (not logged in, rate limit low)."""
    gh = gh or Reader()
    now = now or time.time()
    cfg = config()
    limits = limits or cfg["limits"]
    r0 = rate(gh)
    if r0["core_remaining"] is not None and r0["core_remaining"] < RATE_FLOOR:
        when = time.strftime("%H:%M", time.localtime(r0["reset"])) if r0.get("reset") else "soon"
        raise Stop(f"GitHub says only {r0['core_remaining']} reads are left this hour; stopping so nothing else breaks. "
                   f"It refills at {when}.", 1)
    if not owner and not repos:
        d, why = gh.json("api", "user")
        owner = (d or {}).get("login")
        if not owner:
            raise Stop("Could not tell who you are on GitHub. Run: gh auth login")
    since = now - 3600
    if repos:
        names = [{"nameWithOwner": x, "pushedAt": None} for x in repos]
        scope = " ".join(f"repo:{x}" for x in repos)
        if len(repos) == 1:
            owner = owner or repos[0].split("/")[0]
    else:
        d, why = gh.json("repo", "list", owner, "--no-archived", "--limit", "1000", "--json", "nameWithOwner,pushedAt")
        if d is None:
            raise Stop("Could not list the repositories of " + owner + ": " + (why.strip().splitlines() or ["?"])[0][:120])
        names = d
        scope = f"user:{owner}"
    work = [(x["nameWithOwner"], repos is not None or (ts(x.get("pushedAt")) or 0) >= since) for x in names]
    with ThreadPoolExecutor(max_workers=READERS) as pool:
        futs = [pool.submit(read_repo, gh, full, since, want, cool) for full, want in work]
        pr_fut = pool.submit(read_prs, gh, scope, since)
        reads = [f.result() for f in futs]
        prs, merged = pr_fut.result()
    try:
        r1 = rate(gh)
    except Stop:
        r1 = r0
    info = {"core_remaining": r1["core_remaining"], "core_limit": r1["core_limit"],
            "graphql_remaining": r1["graphql_remaining"]}
    return build(reads, prs, merged, limits, now, info, gh.calls, owner or "", repos)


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
    a = res["api"]
    L += ["", "GitHub lets only so many jobs run at once on this plan; the rest wait. Slow is not stuck.",
          f"({a['calls']} API calls; {a.get('core_remaining')} of {a.get('core_limit')} reads left this hour)",
          "NEXT: " + (f"fk gh --repo {sorted(busy, key=lambda k: -busy[k]['waiting'])[0]}" if busy and not repo
                      else "fk gh --all")]
    return "\n".join(L)


def usage():
    return ("fk gh                    the GitHub sitrep: runners used and free, the queue, pull requests, the last hour\n"
            "fk gh --repo OWNER/NAME  one repo in detail          fk gh --all   quiet repos too\n"
            "fk gh --json             everything as data          fk gh --watch 60   refresh (Ctrl+C stops)\n"
            "fk gh --limits linux=21,windows=20,macos=5   plan limits for this call (default: ghnow.yaml)\n"
            "fk ci now                the same\n"
            "Read-only: it never cancels or restarts anything. Limits per system: fieldkit/github/ghnow.yaml.")


def main(argv=None):
    import argparse
    from fieldkit.core import lowprio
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
    limits = parse_limits(a.limits, config()["limits"])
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
                print("\033[2J\033[H", end="")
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
