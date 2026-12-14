"""A fake `gh` for tests and e2e: answers the calls fieldkit gh makes from a scenario JSON file (FAKE_GH_SCENARIO).

Scenario: auth (bool), user, rate {remaining, limit}, repos [{nameWithOwner, pushedAt}], runs {repo: {in_progress: [run],
queued: [run], recent: [run]}}, jobs {run id: [job]}, prs [node], merged (int). Prints what gh prints.
Point fieldkit at it with FIELDKIT_GH='["python", "tests/fake_gh.py"]'."""
import json
import os
import sys
from datetime import datetime, timezone


def main(argv):
    sc = json.load(open(os.environ["FAKE_GH_SCENARIO"], encoding="utf-8"))
    if not sc.get("auth", True):
        sys.stderr.write("To get started with GitHub CLI, please run:  gh auth login\n")
        return 4

    def out(d):
        print(json.dumps(d))
        return 0

    if argv[:2] == ["api", "rate_limit"]:
        r = sc.get("rate") or {"remaining": 4000, "limit": 5000}
        return out({"resources": {"core": {**r, "used": r["limit"] - r["remaining"], "reset": 1900000000},
                                   "graphql": {"remaining": 4900, "limit": 5000, "used": 100, "reset": 1900000000}}})
    if argv[:2] == ["api", "user"]:
        return out({"login": sc.get("user", "acme")})
    if argv[:2] == ["repo", "list"]:
        return out(sc.get("repos", []))
    if argv[:2] == ["api", "graphql"]:
        if any("viewer{" in a for a in argv):                      # every repository you can reach (ghcore.reachable)
            nodes = [{"nameWithOwner": r["nameWithOwner"], "pushedAt": r.get("pushedAt"),
                      "viewerPermission": r.get("perm", "ADMIN"),
                      "owner": {"login": r["nameWithOwner"].split("/")[0], "__typename": r.get("kind", "User")}}
                     for r in sc.get("repos", [])]
            return out({"data": {"viewer": {"login": sc.get("user", "acme"), "repositories": {
                "pageInfo": {"hasNextPage": False}, "nodes": nodes}}}})
        if any("refs(refPrefix" in a for a in argv):              # fk gh branches: one repository's branches
            kv = dict(a.split("=", 1) for a in argv if "=" in a and not a.startswith("query="))
            repo = f"{kv.get('o')}/{kv.get('n')}"
            nodes = [{"name": b["name"], "target": {"committedDate": b.get("date")},
                      "associatedPullRequests": {"nodes": [b["pr"]] if b.get("pr") else []}}
                     for b in sc.get("branches", {}).get(repo, [])]
            return out({"data": {"repository": {"defaultBranchRef": {"name": "main"},
                                                "refs": {"pageInfo": {"hasNextPage": False}, "nodes": nodes}}}})
        if any("c:search" in a for a in argv):                    # fk gh --since: merged, opened, closed counts
            c = sc.get("counts", {})
            return out({"data": {k: {"issueCount": c.get(k, 0)} for k in ("m", "o", "c")}})
        if any("mergeStateStatus" in a for a in argv):          # the detailed pull request query (fk gh pr)
            nodes = sc.get("pr_detail", [])
            return out({"data": {"search": {"issueCount": len(nodes), "pageInfo": {"hasNextPage": False}, "nodes": nodes}}})
        return out({"data": {"open": {"issueCount": len(sc.get("prs", [])), "pageInfo": {"hasNextPage": False},
                                      "nodes": sc.get("prs", [])}, "merged": {"issueCount": sc.get("merged", 0)}}})
    path = [a for a in argv if a.startswith("repos/")][0]
    repo = "/".join(path.split("/")[1:3])
    runs = sc.get("runs", {}).get(repo, {})
    if "/actions/jobs/" in path and path.endswith("/logs"):
        jid = path.split("/jobs/")[1].split("/")[0]
        log = sc.get("logs", {}).get(jid)
        if log is None:
            sys.stderr.write("gh: <?xml version=\"1.0\"?><Error><Code>BlobNotFound</Code></Error> (HTTP 404)\n")
            return 1
        sys.stdout.write(log)
        return 0
    if "/pulls/" in path:
        return out(sc.get("pulls", {}).get(path.split("/pulls/")[1].split("/")[0], {}))
    if path.endswith("/releases") or "/releases?" in path:
        return out(sc.get("releases", {}).get(repo, []))
    if "/jobs" in path:
        rid = path.split("/runs/")[1].split("/")[0]
        return out({"jobs": sc.get("jobs", {}).get(rid, [])})
    if "status=in_progress" in path:
        return out({"workflow_runs": runs.get("in_progress", [])})
    if "status=queued" in path:
        return out({"workflow_runs": runs.get("queued", [])})
    return out({"workflow_runs": runs.get("recent", [])})


def t(s):
    return None if s is None else datetime.fromtimestamp(s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def job(os_label, status, now, created_ago=0, dur=None, runner=True):
    started = None if status == "queued" else now - (dur or 60) - 5
    return {"status": status, "labels": [os_label], "created_at": t(now - created_ago), "started_at": t(started),
            "completed_at": t(now - 5) if status == "completed" else None,
            "runner_name": "GitHub Actions 1" if (runner and status != "queued") else None}


def busy_scenario(now):
    """Alpha: Windows full (20/20) with 30 waiting for 34 min, Linux 18 of 21, macOS 1 of 5; Beta quiet; five PRs."""
    def run(i, br, ev, c):
        return {"id": i, "name": "ci", "head_branch": br, "event": ev, "status": "completed", "conclusion": c,
                "created_at": t(now - 900), "updated_at": t(now - 300)}

    def pr(n, br, roll, mg="MERGEABLE"):
        return {"number": n, "title": f"change {n}", "isDraft": False, "mergeable": mg, "headRefName": br,
                "repository": {"nameWithOwner": "acme/Alpha"},
                "commits": {"nodes": [{"commit": {"statusCheckRollup": roll and {"state": roll}}}]}}

    jobs = {"1": [job("windows-latest", "in_progress", now) for _ in range(20)]
            + [job("windows-latest", "completed", now, dur=600)],
            "2": [job("ubuntu-latest", "in_progress", now) for _ in range(18)] + [job("macos-latest", "in_progress", now)],
            "3": [job("windows-latest", "queued", now, created_ago=34 * 60) for _ in range(30)]}
    return {"auth": True, "user": "acme", "merged": 3,
            "repos": [{"nameWithOwner": "acme/Alpha", "pushedAt": t(now - 60)},
                      {"nameWithOwner": "acme/Beta", "pushedAt": t(now - 86400 * 30)}],
            "runs": {"acme/Alpha": {"in_progress": [{"id": 1, "name": "ci", "head_branch": "fix/a"},
                                                    {"id": 2, "name": "ci", "head_branch": "fix/b"}],
                                    "queued": [{"id": 3, "name": "ci", "head_branch": "fix/c"}],
                                    "recent": [run(10, "fix/x", "pull_request", "failure"),
                                               run(11, "fix/y", "pull_request", "cancelled"),
                                               run(12, "main", "push", "success")]},
                     "acme/Beta": {}},
            "jobs": jobs,
            "prs": [pr(1, "fix/a", "PENDING"), pr(2, "fix/c", "PENDING"), pr(3, "fix/z", "SUCCESS"),
                    pr(4, "fix/q", "FAILURE"), pr(5, "fix/w", None, "CONFLICTING")]}


def detail_scenario(now):
    """Pull requests for fk gh pr: main green; #1 running, #2 queued, #3 red (own fault), #4 conflicting, #5 stale,
    #6 stuck (a check still running 7 h), #7 green. Failed run 900000001 has a pytest log; its other job has none."""
    def chk(name, status, concl=None, started=None):
        return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": concl,
                "startedAt": t(started), "detailsUrl": "https://github.com/acme/App/actions/runs/900000001/job/77"}

    def pr(n, checks, mg="MERGEABLE", ms="CLEAN", upd=60, draft=False):
        return {"number": n, "title": f"change {n}", "isDraft": draft, "mergeable": mg, "mergeStateStatus": ms,
                "createdAt": t(now - 86400), "updatedAt": t(now - upd * 60), "headRefName": f"fix/{n}",
                "headRefOid": "abcdef0123456789",
                "repository": {"nameWithOwner": "acme/App", "defaultBranchRef": {"target": {"statusCheckRollup": {"state": "SUCCESS"}}}},
                "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "PENDING", "contexts": {"nodes": checks}}}}]}}
    ok = chk("lint", "COMPLETED", "SUCCESS")
    return {"auth": True, "user": "acme", "pr_detail": [
        pr(1, [ok, chk("tests-linux", "IN_PROGRESS", started=now - 600)]),
        pr(2, [ok, chk("tests-windows", "QUEUED")]),
        pr(3, [ok, chk("tests-linux", "COMPLETED", "FAILURE")]),
        pr(4, [ok], mg="CONFLICTING", ms="DIRTY"),
        pr(5, [ok], upd=60 * 24 * 5),
        pr(6, [ok, chk("tests-windows", "IN_PROGRESS", started=now - 7 * 3600)]),
        pr(7, [ok])],
        "jobs": {"900000001": [{"id": 77, "name": "tests-linux", "conclusion": "failure"},
                               {"id": 78, "name": "tests-windows", "conclusion": "failure"},
                               {"id": 79, "name": "lint", "conclusion": "success"}]},
        "logs": {"77": "2026-12-12T01:00:00.1Z \x1b[31mcollected 3 items\x1b[0m\n2026-12-12T01:00:01Z FAILED tests/test_a.py::test_one - assert 1 == 2\n"
                       "2026-12-12T01:00:02Z FAILED tests/test_b.py::test_two\n2026-12-12T01:00:03Z ===== 2 failed, 1 passed =====\n"}}


def history_scenario(now):
    """fk gh runs/branches/--since: acme/App with a red main that turned green, a re-run that passed, a queued run,
    jobs with known queue waits (one skipped), five kinds of branch, one draft release."""
    def run(i, br, ev, status, concl, ago, attempt=1):
        return {"id": i, "name": "ci", "head_branch": br, "event": ev, "status": status, "conclusion": concl,
                "run_attempt": attempt, "created_at": t(now - ago), "run_started_at": t(now - ago + 30),
                "updated_at": t(now - ago + 600), "html_url": f"https://github.com/acme/App/actions/runs/{i}"}

    def jb(os_label, created_ago, wait, dur, concl="success"):
        return {"status": "completed", "conclusion": concl, "labels": [os_label], "name": "t",
                "created_at": t(now - created_ago), "started_at": t(now - created_ago + wait),
                "completed_at": t(now - created_ago + wait + dur)}
    recent = [run(1, "main", "push", "completed", "failure", 7200), run(2, "main", "push", "completed", "success", 3600),
              run(3, "fix/a", "pull_request", "completed", "success", 3000, attempt=2),
              run(4, "fix/b", "pull_request", "completed", "cancelled", 2000),
              run(5, "fix/c", "pull_request", "completed", "failure", 1000),
              run(6, "fix/d", "pull_request", "queued", None, 300)]
    return {"auth": True, "user": "acme", "counts": {"m": 4, "o": 6, "c": 1},
            "repos": [{"nameWithOwner": "acme/App", "pushedAt": t(now - 60)}],
            "runs": {"acme/App": {"recent": recent}},
            "jobs": {"1": [jb("ubuntu-latest", 7200, 120, 300)], "2": [jb("ubuntu-latest", 3600, 600, 300)],
                     "3": [jb("windows-latest", 3000, 60, 900), jb("windows-latest", 3000, 0, 0, "skipped")],
                     "4": [], "5": [jb("ubuntu-latest", 1000, 0, 60, "failure")],
                     "6": [{"status": "queued", "conclusion": None, "labels": ["windows-latest"],
                            "created_at": t(now - 300), "started_at": None, "completed_at": None}]},
            "branches": {"acme/App": [
                {"name": "main", "date": t(now)},
                {"name": "done", "date": t(now - 86400 * 9), "pr": {"number": 7, "state": "MERGED"}},
                {"name": "dropped", "date": t(now - 86400 * 2), "pr": {"number": 8, "state": "CLOSED"}},
                {"name": "old", "date": t(now - 86400 * 20)},
                {"name": "fresh", "date": t(now - 3600)},
                {"name": "live", "date": t(now - 600), "pr": {"number": 9, "state": "OPEN"}}]},
            "releases": {"acme/App": [{"tag_name": "v2", "draft": True, "created_at": t(now - 100)},
                                      {"tag_name": "v1", "draft": False, "published_at": t(now - 86400 * 30)}]}}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
