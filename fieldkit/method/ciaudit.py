# Version: 1.0.0 · updated 26-11-02-03-10
"""What CI really ran: per pull-request run of the tests workflow, the selection line ci_tests.py printed (the whole
suite, N test files, or no code), its wall time, and the files that sent it to the whole suite.

    fieldkit ciaudit [--repo OWNER/NAME] [--since YYYY-MM-DD] [--limit N] [--max-whole-share 0.1] [--json]
    fieldkit ciaudit replay [--covmap covmap.json] [--runs 20] [--repo OWNER/NAME] [--json]   (C4.4)

Born 2026-11-02: 17 of 38 PR runs since 2026-10-26 ran the whole suite (421 min against 49 min targeted) because a
data file had no mapped test; nobody had counted. Exit 3 when the share of whole-suite runs is above the budget.
Reads GitHub through `gh` (run list + each run's log); writes nothing.
"""
import argparse
import json
import os
import re
from fieldkit import proc as fkproc
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

LINE = re.compile(r"ci-tests: (no test covers (?P<files>.+?): the whole suite|the whole suite|"
                  r"(?P<n>\d+) test file\(s\) cover the change|no code changed - no tests|"
                  r"the merged tree equals the pull request's tree.*)")


def _gh(args, run=fkproc.run):
    r = run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout or "", r.stderr or ""


def classify(log):
    """-> (kind, files): kind whole | targeted | none | unknown; files that sent it to the whole suite."""
    m = LINE.search(log or "")
    if not m:
        return "unknown", []
    if m.group("files"):
        return "whole", [f.strip() for f in m.group("files").split(",")]
    if m.group(0).startswith("ci-tests: the whole suite"):
        return "whole", []
    if m.group("n"):
        return "targeted", []
    return "none", []


def _secs(a, b):
    f = "%Y-%m-%dT%H:%M:%SZ"
    try:
        return (datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds()
    except (TypeError, ValueError):
        return 0.0


def cache_path(repo):
    return Path.home() / ".fieldkit" / f"ciaudit-{(repo or 'here').replace('/', '_')}.json"


def _cache_load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _cache_save(path, known):
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(known), encoding="utf-8")
    except OSError:
        pass                                              # only a cache: the next audit reads the logs again


def _selection(known, key, repo, gh):
    """-> (kind, files) of one finished run: from the cache, else from its log (kept when the log was read)."""
    if key not in known:                                  # a finished run's log never changes
        rc, log, _ = gh(["run", "view", key, "--log", *(["--repo", repo] if repo else [])])
        if rc:
            return classify("")
        known[key] = list(classify(log))
    return known[key]


def audit(repo, since=None, limit=100, workflow="tests.yml", gh=None, cache=None):
    gh = gh or _gh
    args = ["run", "list", "--workflow", workflow, "--limit", str(limit), "--json",
            "databaseId,event,createdAt,startedAt,updatedAt,attempt,headBranch,conclusion"]
    if repo:
        args += ["--repo", repo]
    if since:
        args += ["--created", f">={since}"]
    rc, out, err = gh(args)
    if rc:
        raise RuntimeError(f"gh run list: {err.strip()[:300]}")
    runs = [r for r in json.loads(out or "[]") if r.get("event") == "pull_request" and r.get("conclusion")]
    rows = []
    path = cache or cache_path(repo)
    known = _cache_load(path)
    seen = len(known)
    for r in runs:
        kind, files = _selection(known, str(r["databaseId"]), repo, gh)
        rows.append({"run": r["databaseId"], "branch": r.get("headBranch"), "kind": kind, "files": files,
                     "minutes": round(_secs(r.get("startedAt"), r.get("updatedAt")) / 60, 1),
                     "attempt": r.get("attempt"),
                     "lifetime_minutes": round(_secs(r.get("createdAt"), r.get("updatedAt")) / 60, 1),
                     "conclusion": r.get("conclusion")})
    if len(known) != seen:
        _cache_save(path, known)
    return rows


def timeline(repo, run_id, gh=None):
    """Read the timestamps of every attempt of one run, including time between attempts."""
    gh = gh or _gh

    def read(endpoint):
        rc, out, err = gh(["api", endpoint])
        if rc:
            raise RuntimeError(f"gh api {endpoint}: {err.strip()[:300]}")
        data = json.loads(out)
        if not isinstance(data, dict):
            raise ValueError(f"expected an object from {endpoint}")
        return data

    endpoint = f"repos/{repo}/actions/runs/{run_id}"
    run = read(endpoint)
    count = run.get("run_attempt")
    if type(count) is not int or count < 1:
        raise ValueError(f"run {run_id} has no usable attempt count")
    rows = []
    previous_end = None
    for attempt in range(1, count + 1):
        data = read(f"{endpoint}/attempts/{attempt}")
        created, start = data.get("created_at"), data.get("run_started_at")
        end = data.get("updated_at") if data.get("status") == "completed" else None
        # Some reruns report creation seconds after start. There is no defensible queue interval for those.
        queue = _secs(created, start) if created and start else None
        elapsed = _secs(start, end) if start and end else None
        # A per-attempt queue belongs to that attempt, so do not count it again as an inter-attempt gap.
        boundary = min(created, start) if created and start else created or start
        gap = _secs(previous_end, boundary) if previous_end and boundary else None
        rows.append({"attempt": attempt, "created_at": created, "started_at": start, "ended_at": end,
                     "queue_s": queue if queue is not None and queue >= 0 else None,
                     "active_s": elapsed if elapsed is not None and elapsed >= 0 else None,
                     "gap_before_s": max(0, gap) if gap is not None else None,
                     "conclusion": data.get("conclusion")})
        previous_end = end
    return {"run": run_id, "attempts": rows}


def summary(rows):
    by = {k: [r for r in rows if r["kind"] == k] for k in ("whole", "targeted", "none", "unknown")}
    judged = len(by["whole"]) + len(by["targeted"]) + len(by["none"])
    return {"runs": len(rows), "judged": judged,
            **{f"{k}_runs": len(v) for k, v in by.items()},
            **{f"{k}_minutes": round(sum(r["minutes"] for r in v), 1) for k, v in by.items()},
            "whole_share": round(len(by["whole"]) / judged, 3) if judged else 0.0,
            "triggers": Counter(f for r in by["whole"] for f in r["files"]).most_common()}


FAILED = re.compile(r"(?:FAILED|ERROR) (tests/[\w/.\-]+?\.py)")


def red_tests(log):
    """-> the test files a pytest log reports FAILED or ERROR (`FAILED tests/test_x.py::test_y - ...`)."""
    return sorted(set(FAILED.findall(log or "")))


def _git_hunks(root):
    """-> hunks_for(sha) reading the local repository: {path: (hunks, old_source)} of `git diff -U0 merge-base sha`;
    None when the commit is not in the clone."""
    from . import covsel

    def git(*args):
        r = fkproc.run(["git", "-C", root, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise RuntimeError(r.stderr.strip()[:200])
        return r.stdout

    def hunks_for(sha):
        try:
            mb = git("merge-base", "origin/main", sha).strip()
            names = git("diff", "--name-only", mb, sha).split()
        except RuntimeError:
            return None
        out = {}
        for q in names:
            try:
                old = git("show", f"{mb}:{q}")
            except RuntimeError:
                old = None                                            # a new file
            try:
                hunks = covsel.parse_hunks(git("diff", "-U0", mb, sha, "--", q))
            except RuntimeError:
                hunks = None
            out[q] = (hunks, old)
        return out
    return hunks_for


def replay(cmap, runs=20, repo="", gh=None, hunks_for=None, fallback=None, root="."):
    """C4.4: replay the last `runs` red pull-request runs of tests.yml (read-only `gh`): would the coverage selection
    have included every test file that went red? A red test file that is not selected is a MISS.
    `fallback(files)` is the import selection for files the map cannot judge (default: the import rule over the current
    tree: an approximation, the tests of that day may differ). -> rows, one per red run."""
    from . import covsel

    gh = gh or _gh
    hunks_for = hunks_for or _git_hunks(root)
    if fallback is None:
        def fallback(files):
            from fieldkit import testcost
            r = testcost.plan(root, None, paths=files)
            return {"tests": [os.path.relpath(t, root).replace("\\", "/") for t in r["tests"]], "unmapped": r["unmapped"]}
    args = ["run", "list", "--workflow", "tests.yml", "--event", "pull_request", "--status", "failure",
            "--limit", str(runs), "--json", "databaseId,headSha,headBranch"]
    if repo:
        args += ["--repo", repo]
    rc, out, err = gh(args)
    if rc:
        raise RuntimeError(f"gh run list: {err.strip()[:300]}")
    rows = []
    for r in json.loads(out or "[]"):
        rc, log, _ = gh(["run", "view", str(r["databaseId"]), "--log-failed", *(["--repo", repo] if repo else [])])
        red = red_tests(log if rc == 0 else "")
        files = hunks_for(r["headSha"])
        row = {"run": r["databaseId"], "sha": r["headSha"][:10], "branch": r.get("headBranch"), "red": red,
               "selected": [], "missed": [], "unmapped": [], "status": "replayed"}
        if not red:
            row["status"] = "no red test file in the log"
        elif files is None:
            row["status"] = "commit not in the local clone"
        else:
            cov = covsel.coverage_plan(
                sorted(files), cmap, lambda q: files[q][0], lambda q: files[q][1], fallback)
            row["selected"], row["unmapped"] = cov["tests"], cov["unmapped"]
            row["missed"] = [t for t in red if t not in cov["tests"]]
        rows.append(row)
    return rows


def replay_summary(rows):
    done = [r for r in rows if r["status"] == "replayed"]
    missed = [r for r in done if r["missed"]]
    return {"red_runs": len(rows), "replayed": len(done), "skipped": len(rows) - len(done),
            "red_tests": sum(len(r["red"]) for r in done), "misses": sum(len(r["missed"]) for r in done),
            "runs_with_misses": len(missed), "gate": "union" if missed else "import"}


def replay_main(argv):
    ap = argparse.ArgumentParser(prog="fieldkit ciaudit replay", description="would the coverage selection have caught "
                                 "every test that went red in the last N red pull-request runs?")
    ap.add_argument("--covmap", default=os.environ.get("FIELDKIT_COVMAP") or "covmap.json")
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--repo", default="")
    ap.add_argument("--root", default=".")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        cmap = json.loads(open(a.covmap, encoding="utf-8").read())
        if cmap.get("schema") != 1:
            raise ValueError(f"{a.covmap}: not a covmap (schema 1)")
        rows = replay(cmap, a.runs, a.repo, root=a.root)
    except (OSError, RuntimeError, ValueError) as e:
        print(f"ciaudit replay: {e}")
        return 1
    s = replay_summary(rows)
    if a.json:
        print(json.dumps({"summary": s, "runs": rows}, ensure_ascii=False))
    else:
        for r in rows:
            print(f"  {r['run']} {r['sha']} {r['status']:<10} red {len(r['red'])} missed {len(r['missed'])}  {r['branch']}"
                  + "".join(f"\n      MISS {t}" for t in r["missed"]))
        print(f"ciaudit replay: {s['replayed']} of {s['red_runs']} red run(s) replayed, {s['red_tests']} red test file(s), "
              f"{s['misses']} miss(es)")
        print("NEXT: " + ("selection_gate stays import: the gate for the coverage selection is union (never flipped here)"
                          if s["misses"] else "0 misses: the owner may review flipping selection_gate; it stays import until then"))
    return 3 if s["misses"] else 0


def gate_costs(runs, merges_per_day=1000, days=30):
    """G17.27 (relapse plan step 6.5): what each GitHub check costs and catches. RUNS: [{"id", "event", "jobs": [{"name",
    "started_at", "completed_at", "conclusion", "run_attempt"}]}] (the shape of the Actions jobs API). A check's name
    is its job name without a shard number. -> rows sorted by cost: runs, minutes per run, caught (a job that ended
    red on a pull request's FIRST attempt), and minutes and runner slots per day when 1,000 merges a day each pay
    for it (scaled from the pull-request runs seen: one run per merge)."""
    pr_runs = [r for r in runs if r.get("event") in ("pull_request", "merge_group")] or list(runs)
    n = max(len(pr_runs), 1)
    stat = {}
    for r in pr_runs:
        for j in r.get("jobs") or []:
            if j.get("conclusion") in ("skipped", "cancelled", None):     # it ran nothing (or did not finish): no cost, no catch
                continue
            name = re.sub(r"\s*,\s*\d+(/\d+)?\)$", ")", str(j.get("name") or "?"))
            name = re.sub(r"\s+\d+(/\d+)?$", "", name).strip() or "?"
            t = stat.setdefault(name, {"check": name, "runs": 0, "minutes": 0.0, "caught": 0})
            t["runs"] += 1
            t["minutes"] += _secs(j.get("started_at"), j.get("completed_at")) / 60
            if j.get("conclusion") == "failure" and int(j.get("run_attempt") or 1) == 1:
                t["caught"] += 1
    rows = []
    for t in stat.values():
        per_merge = t["minutes"] / n                      # runner minutes this check costs each merge
        rows.append({**t, "minutes": round(t["minutes"], 1), "per_run_min": round(t["minutes"] / max(t["runs"], 1), 2),
                     "per_day_min": round(per_merge * merges_per_day), "slots": round(per_merge * merges_per_day / 1440, 1),
                     "caught_per_1000_runs": round(t["caught"] * 1000 / n, 1), "days": days,
                     "min_per_catch": round(t["minutes"] / t["caught"], 1) if t["caught"] else None})
    rows.sort(key=lambda x: -x["per_day_min"])
    return rows

def _origin_repo():
    """OWNER/NAME of this checkout's origin, or "" when there is none."""
    r = fkproc.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/*$", (r.stdout or "").strip())
    return m.group(1) if m else ""


def fetch_runs(repo, workflow, limit, gh=None):
    """-> [{"id", "event", "jobs"}] of the last LIMIT runs of WORKFLOW, read through the one cached GitHub reader
    (fieldkit/github/ghcore.py), not the bare `gh` program: a job session has no signed-in `gh`; the reader has the
    shared token, the ETag cache and the one rate limit (G17.27)."""
    if not repo:
        raise RuntimeError("no repository: give --repo OWNER/NAME")
    if gh is None:
        from fieldkit.github import ghcore
        gh = ghcore.reader()
    data, err = gh.json("api", f"repos/{repo}/actions/workflows/{workflow}/runs?per_page={min(int(limit), 100)}")
    if data is None:
        raise RuntimeError(f"runs of {workflow}: {str(err).strip()[:300]}")
    runs = []
    for r in (data.get("workflow_runs") or [])[:limit]:
        jobs, _ = gh.json("api", f"repos/{repo}/actions/runs/{r['id']}/jobs?per_page=100")
        if jobs is not None:
            runs.append({"id": r["id"], "event": r.get("event"), "jobs": jobs.get("jobs", [])})
    return runs


def gates_main(argv):
    ap = argparse.ArgumentParser(prog="fieldkit ciaudit gates", description="what every GitHub check costs per day at 1,000 merges a day, and what it caught")
    ap.add_argument("--repo", default="")
    ap.add_argument("--limit", type=int, default=60, help="how many recent runs to read")
    ap.add_argument("--workflow", default="tests.yml")
    ap.add_argument("--merges-per-day", type=int, default=1000)
    ap.add_argument("--from-file", help="a JSON list of runs with their jobs, instead of asking GitHub")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.from_file:
            runs = json.loads(open(a.from_file, encoding="utf-8").read())
        else:
            runs = fetch_runs(a.repo or _origin_repo(), a.workflow, a.limit)
    except (OSError, RuntimeError, ValueError) as e:
        print(f"ciaudit gates: {e}")
        return 1
    rows = gate_costs(runs, a.merges_per_day)
    if a.json:
        print(json.dumps({"merges_per_day": a.merges_per_day, "runs": len(runs), "gates": rows}, ensure_ascii=False))
        return 0
    print(f"{len(runs)} runs read; cost per day at {a.merges_per_day:,} merges a day")
    for t in rows:
        print(f"  {t['check'][:34]:<34} {t['per_day_min']:>8,} min/day {t['slots']:>6} slots  caught {t['caught']}/{t['runs']}"
              + ("" if t["caught"] else "   CATCHES NOTHING in these runs: merge it into another or remove it"))
    print("NEXT: put this table in the relapse plan and the sitrep; a gate that costs more than it catches goes by a PR with these numbers")
    return 0

def main(argv=None):
    if argv and argv[0] == "gates":
        return gates_main(argv[1:])
    if argv and argv[0] == "replay":
        return replay_main(argv[1:])
    ap = argparse.ArgumentParser(prog="fieldkit ciaudit", description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default="", help="OWNER/NAME (default: the current checkout's GitHub repository)")
    ap.add_argument("--since", default="", help="YYYY-MM-DD: runs created on or after")
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--workflow", default="tests.yml")
    ap.add_argument("--max-whole-share", type=float, default=0.1, help="budget: whole-suite runs / judged runs")
    ap.add_argument("--run", type=int, help="show queue, active time and gaps for each attempt of one run")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.run is not None:
            if a.run < 1:
                ap.error("--run must be a positive run ID")
            repo = a.repo
            if not repo:
                rc, repo, err = _gh(["repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"])
                if rc:
                    raise RuntimeError(f"gh repo view: {err.strip()[:300]}")
            report = timeline(repo.strip(), a.run)
            if a.json:
                print(json.dumps(report))
            else:
                def seconds(value):
                    return f"{value:,.0f} s" if value is not None else "unknown"

                for row in report["attempts"]:
                    print(f"attempt {row['attempt']}: queue {seconds(row['queue_s'])}, "
                          f"active {seconds(row['active_s'])}, "
                          f"prior gap {seconds(row['gap_before_s'])}, {row['conclusion'] or 'pending'}")
                print("NEXT: nothing to do")
            return 0
        rows = audit(a.repo, a.since, a.limit, a.workflow)
    except (RuntimeError, ValueError) as e:
        print(f"ciaudit: {e}")
        return 1
    s = summary(rows)
    over = s["whole_share"] > a.max_whole_share
    if a.json:
        print(json.dumps({"summary": s, "runs": rows, "over_budget": over}, ensure_ascii=False))
    else:
        for r in rows:
            print(f"  {r['run']}  {r['kind']:<8} {r['minutes']:>6} min  {r['branch']}"
                  + (f"  <- {', '.join(r['files'])}" if r["files"] else ""))
        print(f"ciaudit: {s['runs']} PR run(s); whole suite {s['whole_runs']} ({s['whole_minutes']} min), targeted "
              f"{s['targeted_runs']} ({s['targeted_minutes']} min), no code {s['none_runs']}, unreadable "
              f"{s['unknown_runs']}; whole-suite share {s['whole_share']:.0%} (budget {a.max_whole_share:.0%})")
        for f, n in s["triggers"]:
            print(f"  trigger {n}x {f}")
        print("NEXT: " + ("map each trigger in tests/testmap.yaml (fieldkit testcost unmapped --all)" if over
                          else "nothing to do"))
    return 3 if over else 0


if __name__ == "__main__":
    sys.exit(main())
