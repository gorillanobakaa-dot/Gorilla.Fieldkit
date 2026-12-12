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


def job(os_label, status, now, created_ago=0, dur=None):
    started = None if status == "queued" else now - (dur or 60) - 5
    return {"status": status, "labels": [os_label], "created_at": t(now - created_ago), "started_at": t(started),
            "completed_at": t(now - 5) if status == "completed" else None}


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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
