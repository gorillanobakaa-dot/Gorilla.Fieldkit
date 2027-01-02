"""`fk gh rerun`, `update`, `close`, `supersede`: the four things `fk gh` may DO, each only on proof, each logged.

Owner 2026-12-12 (W3, docs/GITHUB-HARNESS.md). LONG HORIZON core rule: no action fires on time alone.

    fk gh rerun RUN|PR [--repo O/N]      re-run the FAILED jobs, once per head commit. Proof: GitHub says the run
                                         failed (or timed out). A queued or running run is refused: it is waiting.
    fk gh update PR [--repo O/N]         bring main into the pull request with GitHub's update-branch, once per head.
                                         Proof: GitHub says the branch is BEHIND. A conflict is refused with the
                                         exact local path (fieldkit ship update, then fieldkit ship push).
    fk gh close PR --why WORDS --carried-by N   close a pull request whose work another one carries. Proof: N exists
                                         in the same repository and is open or merged. The branch is NOT deleted
                                         (that stays fieldkit ship prune). An EMPTY pull request (GitHub counts
                                         0 changed files) needs only --why: there is no work to carry.
    fk gh supersede RUN [--repo O/N]     cancel a QUEUED main run that a newer main run replaces (mandate class
                                         'superseded-main-run'). Proof: the run is queued (never running), a push on
                                         main, and a newer run of the SAME workflow on main exists whose commit
                                         contains this run's commit. Logged with both ids.
    all take --dry-run (say what would happen, change nothing) and --json.

The writes go through the ship train's own GitHub actor (fieldkit/method/train.py GH: update_branch, rerun_failed,
comment), with ship's credential; the reads go through the one cached door (ghcore). Every action, done or refused,
is one line in state/ghnow/actions.jsonl with its reason. Cancel is offered only as `supersede`. Never offered: any other cancel, a tag move, a push, a branch delete.
"""
from __future__ import annotations

import json
import sys
import time

from fieldkit.github import ghcore
from fieldkit.github.ghcore import Stop

FAILED = ("failure", "timed_out")


# ---- the actor and the log ----------------------------------------------------------------------------------------
def actor(slug):
    """The ship train's GitHub actor, for any repository by its OWNER/NAME (not only this checkout)."""
    from fieldkit import proc
    from fieldkit.method import train

    class SlugGH(train.GH):
        def __init__(self, s, run=proc.run):
            self.repo, self.run, self.slug = ".", run, s
    return SlugGH(slug)


def log_file():
    return ghcore.state_dir() / "actions.jsonl"


def done_before(action, repo, head):
    found = None
    try:
        with open(log_file(), encoding="utf-8", errors="replace") as fh:
            for x in fh:                             # one line held at a time; parse only lines that name this head
                if head and str(head) not in x:
                    continue
                try:
                    r = json.loads(x)
                except ValueError:
                    continue
                if r.get("action") == action and r.get("repo") == repo and r.get("head") == head and r.get("result") == "done":
                    found = r                        # the last one in the file is the newest
    except OSError:
        return None
    return found


def record(row):
    row = {"at": int(time.time()), **row}
    try:
        f = log_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError:
        pass
    return row


def default_repo():
    try:
        from fieldkit.core import sync
        return sync._slug(".")
    except Exception:  # noqa: BLE001 - not a checkout: the caller names the repository
        return None


# ---- reading the proof --------------------------------------------------------------------------------------------
def pr_facts(gh, repo, n):
    d, why = gh.json("api", f"repos/{repo}/pulls/{n}")
    if not d:
        raise Stop(f"Pull request #{n} of {repo} could not be read: {(why or 'no answer').strip()[:120]}")
    return {"number": n, "state": d.get("state"), "merged": bool(d.get("merged_at")), "head": (d.get("head") or {}).get("sha"),
            "branch": (d.get("head") or {}).get("ref"), "mergeable_state": d.get("mergeable_state"),
            "base": (d.get("base") or {}).get("ref") or "main",
            "title": d.get("title") or "", "files": d.get("changed_files")}


def runs_of_head(gh, repo, head):
    d, _ = gh.json("api", f"repos/{repo}/actions/runs?head_sha={head}&per_page=100")
    return [{"id": r.get("id"), "name": r.get("name"), "status": r.get("status"), "conclusion": r.get("conclusion")}
            for r in (d or {}).get("workflow_runs") or []]


# ---- the actions --------------------------------------------------------------------------------------------------
def rerun(target, repo, gh=None, act=None, dry=False):
    gh = gh or ghcore.reader()
    t = int(target)
    if t >= 10_000_000:                                   # a run id
        d, why = gh.json("api", f"repos/{repo}/actions/runs/{t}")
        if not d:
            raise Stop(f"Run {t} of {repo} could not be read: {(why or '').strip()[:120]}")
        head = d.get("head_sha")
        runs = [{"id": t, "name": d.get("name"), "status": d.get("status"), "conclusion": d.get("conclusion")}]
    else:
        head = pr_facts(gh, repo, t)["head"]
        runs = runs_of_head(gh, repo, head)
    base = {"action": "rerun", "repo": repo, "target": t, "head": head}
    failed = [r for r in runs if r["status"] == "completed" and r["conclusion"] in FAILED]
    live = [r for r in runs if r["status"] != "completed"]
    if not failed:
        why = (f"{len(live)} run(s) still waiting or running on this head: that is waiting, not failing; nothing to re-run"
               if live else "no failed run on this head (GitHub says nothing failed)")
        return record({**base, "result": "refused", "why": why, "next": f"fk gh pr {t}" if t < 10_000_000 else "fk gh runs"})
    prev = done_before("rerun", repo, head)
    if prev:
        return record({**base, "result": "refused", "why": "already re-run once for this head (at "
                       + time.strftime("%H:%M", time.localtime(prev["at"])) + "); a second red is a real failure",
                       "next": f"fk gh log {t} --repo {repo}"})
    why = "GitHub says " + ", ".join(f"{r['name']} {r['conclusion']}" for r in failed[:3])
    if dry:
        return {**base, "result": "dry-run", "why": why, "would": f"re-run the failed jobs of {len(failed)} run(s)"}
    act = act or actor(repo)
    if t >= 10_000_000:
        rc, _, err = act._gh("run", "rerun", str(t), "-R", repo, "--failed")
        ok, ids, msg = rc == 0, [t], err.strip()[:160]
    else:
        ok, ids, msg = act.rerun_failed(head)
    return record({**base, "result": "done" if ok else "failed", "why": why, "runs": ids, "error": None if ok else msg,
                   "next": (f"fieldkit ship ci-wait {t}" if t < 10_000_000 else "fk gh runs") if ok else f"fk gh log {t} --repo {repo}"})


def _no_update(base, n, repo, head):
    """G19.468: a merged member's branch is not touched while the batch that carries it is tested."""
    from fieldkit.method import batch
    if b := batch.in_open_batch(".", n):
        return record({**base, "result": "refused", "why": f"#{n} is in batch #{b}, which is still being tested; a merge of "
                       "main on its branch would only put a red head on work that is merging", "next": f"fk gh pr {b}"})
    if done_before("update", repo, head):
        return record({**base, "result": "refused", "why": "already updated once at this head; GitHub is still making "
                       "the new commit (slow is not stuck)", "next": f"fk gh pr {n}"})
    return None


def update(n, repo, gh=None, act=None, dry=False):
    gh = gh or ghcore.reader()
    p = pr_facts(gh, repo, int(n))
    base = {"action": "update", "repo": repo, "target": int(n), "head": p["head"]}
    if p["state"] != "open":
        return record({**base, "result": "refused", "why": f"#{n} is {'merged' if p['merged'] else p['state']}", "next": "fk gh pr"})
    ms = (p["mergeable_state"] or "").lower()
    if ms == "dirty":
        return record({**base, "result": "refused", "why": "it conflicts with main: GitHub cannot merge main in by itself",
                       "next": f"in a checkout of {p['branch']}: fieldkit ship update, then fieldkit ship push --auto"})
    behind = None
    if ms != "behind":                         # "behind" shows only under the up-to-date rule; else GitHub's compare
        cmp_, _ = gh.json("api", f"repos/{repo}/compare/{p['base']}...{p['head']}")
        behind = (cmp_ or {}).get("behind_by")
    if ms != "behind" and not behind:
        return record({**base, "result": "refused", "why": f"GitHub says the branch is not behind {p['base']} "
                       f"({ms or 'unknown'}, behind by {behind if behind is not None else 'unknown'}); nothing to bring in",
                       "next": f"fk gh pr {n}"})
    if refused := _no_update(base, n, repo, p["head"]):     # after the not-behind refusal: that one is no update
        return refused
    why = f"GitHub says the branch is behind {p['base']}" + (f" by {behind} commit(s)" if behind else "")
    if dry:
        return {**base, "result": "dry-run", "why": why, "would": "GitHub update-branch (merges main into the branch)"}
    ok, msg = (act or actor(repo)).update_branch(int(n), p["head"])
    return record({**base, "result": "done" if ok else "failed", "why": why, "error": None if ok else msg,
                   "next": f"fieldkit ship ci-wait {n}" if ok else f"fk gh pr {n}"})


def close(n, repo, why, carried_by, gh=None, act=None, dry=False):
    gh = gh or ghcore.reader()
    n, carried_by = int(n), int(carried_by) if carried_by else None
    if n == carried_by:
        raise Stop("A pull request cannot carry itself.", 2)
    p = pr_facts(gh, repo, n) if (why or "").strip() else {}
    empty = p.get("files") == 0                        # GitHub's own count; unknown (None) is not empty
    if not p or not (carried_by or empty):
        raise Stop("A close needs both --why WORDS and --carried-by N (the pull request that carries this work); "
                   "only an empty pull request (0 changed files) closes with --why alone.", 2)
    c = pr_facts(gh, repo, carried_by) if carried_by else None
    base = {"action": "close", "repo": repo, "target": n, "head": p["head"], "carried_by": carried_by}
    if p["state"] != "open":
        return record({**base, "result": "refused", "why": f"#{n} is already {'merged' if p['merged'] else p['state']}",
                       "next": "fk gh pr"})
    if c and not (c["state"] == "open" or c["merged"]):
        return record({**base, "result": "refused", "why": f"#{carried_by} is closed without merging: it carries nothing",
                       "next": f"fk gh pr {carried_by}"})
    how = f"carried by #{carried_by} ({'merged' if c['merged'] else 'open'})" if c else "empty (0 changed files)"
    text = (f"Closed as {how}: {why.strip()}\n\n"
            "(fk gh close; the branch is kept: deleting it is fieldkit ship prune)")
    if dry:
        return {**base, "result": "dry-run", "why": why.strip(), "would": f"comment, then close #{n}; branch kept"}
    a = act or actor(repo)
    ok, msg = a.comment(n, text)
    if ok:
        rc, _, err = a._gh("pr", "close", str(n), "-R", repo)
        ok, msg = rc == 0, err.strip()[:160]
    return record({**base, "result": "done" if ok else "failed", "why": why.strip(), "error": None if ok else msg,
                   "next": f"fk gh pr {carried_by}" if ok and c else f"fk gh pr {n}"})


def supersede(run_id, repo, gh=None, act=None, dry=False):
    """Mandate class 'superseded-main-run' (I-100): a queued main run whose commits a newer main run of the same
    workflow already contains costs ~100 jobs for nothing. Cancel only on that proof; running runs are never touched."""
    gh = gh or ghcore.reader()
    rid = int(run_id)
    d, why = gh.json("api", f"repos/{repo}/actions/runs/{rid}")
    if not d:
        raise Stop(f"Run {rid} of {repo} could not be read: {(why or '').strip()[:120]}")
    head, wid = d.get("head_sha"), d.get("workflow_id")
    base = {"action": "supersede", "repo": repo, "target": rid, "head": head}

    def refuse(w, nxt="fk gh runs"):
        return record({**base, "result": "refused", "why": w, "next": nxt})
    failed_job = ""
    if d.get("status") == "in_progress":
        # G18.11 (finding L62): a main run that already FAILED keeps its queued jobs (about 60) in front of the good run.
        # Proof it failed = GitHub itself says one of its jobs ended in failure; nothing else (never time, never silence).
        jobs = ghcore.run_jobs(gh, repo, rid, d.get("run_attempt") or 1)
        bad = [j for j in jobs or [] if j.get("conclusion") == "failure"]
        if bad:
            failed_job = str(bad[0].get("name") or bad[0].get("id"))
    if d.get("status") != "queued" and not failed_job:
        return refuse(f"the run is {d.get('status')}, not queued and with no failed job: running or finished work is never cancelled")
    if d.get("event") != "push" or d.get("head_branch") not in ("main", "master"):
        return refuse("only a push run on main can be superseded; this one is not")
    lst, _ = gh.json("api", f"repos/{repo}/actions/runs?branch={d.get('head_branch')}&event=push&per_page=100")
    mine = d.get("created_at") or "~"
    newer = [r for r in (lst or {}).get("workflow_runs") or []
             if r.get("workflow_id") == wid and r.get("id") != rid and (r.get("created_at") or "") > mine
             and (r.get("status") != "completed" or r.get("conclusion") == "success")]
    newer.sort(key=lambda r: r.get("created_at") or "", reverse=True)     # newest first: it contains the commit in the usual case, one compare
    for r in newer:
        cmp_, _ = gh.json("api", f"repos/{repo}/compare/{head}...{r.get('head_sha')}")
        if (cmp_ or {}).get("status") in ("ahead", "identical"):
            w = (f"main run of workflow {wid} (job {failed_job!r} already failed)" if failed_job
                 else f"queued main run of workflow {wid}") + f"; newer run {r['id']} ({str(r.get('head_sha'))[:8]}) contains commit {str(head)[:8]}"
            if dry:
                return {**base, "result": "dry-run", "why": w, "superseded_by": r["id"], "would": f"cancel queued run {rid}"}
            rc, _, err = (act or actor(repo))._gh("run", "cancel", str(rid), "-R", repo)
            return record({**base, "result": "done" if rc == 0 else "failed", "why": w, "superseded_by": r["id"],
                           "error": None if rc == 0 else err.strip()[:160], "next": "fk gh runs"})
    return refuse("no newer run of the same workflow on main contains this commit: it is waiting, not superseded")


# ---- entry --------------------------------------------------------------------------------------------------------
def usage():
    return ("fk gh rerun RUN|PR [--repo O/N]    re-run the failed jobs, once per head (only when GitHub says it failed)\n"
            "fk gh update PR [--repo O/N]       bring main in with GitHub's update-branch (only when it is BEHIND)\n"
            "fk gh close PR --why WORDS --carried-by N   close work another pull request carries (branch kept)\n"
            "fk gh supersede RUN [--repo O/N]   cancel a QUEUED (or already FAILED) main run a newer main run contains (proof, logged)\n"
            "  --dry-run   say what would happen, change nothing     --json   the result as data\n"
            "Never offered: cancel, a branch delete (fieldkit ship prune), a push (fieldkit ship push), a tag move.\n"
            "Examples: fk gh rerun 1164     fk gh update 1164 --dry-run     fk gh close 1163 --why \"same change\" --carried-by 1164")


def main(verb, argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit gh " + verb, add_help=False)
    ap.add_argument("target", nargs="?")
    ap.add_argument("--repo")
    ap.add_argument("--why", default="")
    ap.add_argument("--carried-by", dest="carried_by")
    ap.add_argument("--dry-run", dest="dry", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a, rest = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    if a.help or rest or not (a.target or "").isdigit() or (a.carried_by and not a.carried_by.isdigit()):
        print(usage())
        print("NEXT: fk gh pr   (find the number first)")
        return 0 if a.help else 2
    repo = a.repo or default_repo()
    try:
        if not repo:
            raise Stop("Name the repository: --repo OWNER/NAME (this folder is not a GitHub checkout).", 2)
        if verb == "rerun":
            res = rerun(a.target, repo, dry=a.dry)
        elif verb == "supersede":
            res = supersede(a.target, repo, dry=a.dry)
        elif verb == "update":
            res = update(a.target, repo, dry=a.dry)
        else:
            res = close(a.target, repo, a.why, a.carried_by, dry=a.dry)
    except Stop as e:
        print(e.text)
        print("NEXT: " + ("gh auth login" if "auth login" in e.text else "fk gh " + verb + " --help"))
        return e.code
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        word = {"done": "DONE", "refused": "NOT DONE", "failed": "FAILED", "dry-run": "WOULD"}[res["result"]]
        print(f"{word}: {verb} #{res['target']} of {repo} - {res.get('would') or res['why']}")
        if res.get("error"):
            print("  GitHub said: " + res["error"])
        if res.get("next"):
            print("NEXT: " + res["next"])
    return {"done": 0, "dry-run": 0, "refused": 3, "failed": 1}[res["result"]]
