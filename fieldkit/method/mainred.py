"""A red main opens a fix job and names the merge that broke it (plan G11.44, GitHub fast path G3, 2026-12-11).

    fieldkit ci mainred [--json]  is main green? exit 3 when it is red, with the merges since the last green (fk mainred)

A pull request now runs only the tests covering its change; the whole suite and every end-to-end job run on main after
the merge and every night. So something has to watch main. The keeper rule `main_red` (keeper.yaml, no model) reads the
runs of tests.yml on main and, when the newest finished one failed, starts ONE fix job whose brief names the merges
between the last green run and the first red one.

Main runs are batched: one runs, only the newest waits, so a result covers every merge since the last one.

Long horizon: one job per red streak while that job runs. When the job ENDED (failed, died, blocked, stopped, or done
with no PR) and main is still red, that is proof nobody is fixing it: the next fix job starts at once, up to
max_jobs_per_streak (2026-12-15: main stayed red 10 h because the one job of the streak died at 16:30 and the old
rule waited `again_h` = 24 h). A new streak is first re-run once (failed jobs only): a red that passes on the same
commit is a flake, not a job. A cancelled run (a newer merge replaced it in the queue) is not a result. Nothing is
reverted, closed or blocked: merging goes on.
"""
import argparse
import json
import os
import re
from pathlib import Path

from ..github import replaced

WORKFLOW = "tests.yml"
RED = ("failure", "timed_out", "startup_failure")
MERGE = re.compile(r"Merge pull request #(\d+)")
BATCH = re.compile(r"\bMerge (?:pull request|PR|PRs)\b[^\n]*")
PLAN_ONLY = ("state/", "docs/", "plan/")


def prs_of(message):
    """Pure (G15.46 item 5): EVERY pull request a merge commit names. A batch merge ("Merge PR #1820 (...) into the batch"
    with the others in its body) hid all but the first, and the tool blamed the wrong one (2026-12-16: #1752, plan files
    only; the cause was #1747). -> [int] in the order named, no repeats."""
    out = []
    for line in (message or "").splitlines():
        if BATCH.match(line.strip()) or line.lstrip().startswith(("-", "*")) or "#" in line:
            for n in re.findall(r"#(\d+)", line):
                if int(n) not in out:
                    out.append(int(n))
    return out


def plan_only(files):
    """Pure: True when a merge changed only plan and document files (never the code that can turn main red)."""
    fs = [str(f).replace("\\", "/") for f in files or []]
    return bool(fs) and all(f.startswith(PLAN_ONLY) or f.endswith(".md") for f in fs)


def rank(merges):
    """Pure: the merges to blame, code changes first (newest first), plan-only merges last."""
    return sorted(merges, key=lambda m: (bool(m.get("plan_only")), -merges.index(m)))


def judge(runs, failed_shas=()):
    """Pure. `runs`: gh run list rows of main, newest first. -> {state: green|red|unknown, pending, first_red, last_green,
    url}. Only success and failure are results, except that a run we cancelled ON PROOF of a failed job (cancel_rest,
    G18.11) counts as the failure it recorded: the cancel never hides the red. `failed_shas`: those commits."""
    pending = any(r.get("status") != "completed" for r in runs)
    runs = [dict(r, conclusion="failure") if r.get("conclusion") == "cancelled" and r.get("headSha") in set(failed_shas)
            else r for r in runs]
    done = [r for r in runs if r.get("status") == "completed" and r.get("conclusion") in ("success", *RED)]
    out = {"state": "unknown", "pending": pending, "first_red": "", "last_green": "", "url": "",
           "newest_red": "", "newest_url": "", "newest_attempt": 1}
    if not done:
        return out
    if done[0]["conclusion"] == "success":
        return dict(out, state="green", last_green=done[0]["headSha"])
    out.update(newest_red=done[0]["headSha"], newest_url=done[0].get("url", ""),
               newest_attempt=int(done[0].get("attempt") or 1))
    for r in done:
        if r["conclusion"] == "success":
            out["last_green"] = r["headSha"]
            break
        out["first_red"], out["url"] = r["headSha"], r.get("url", "")
    return dict(out, state="red")


LIVE = ("queued", "in_progress", "waiting", "pending", "requested")


def rest_to_cancel(runs, failed_jobs):
    """Pure (G18.11, finding L62): -> the runs of main to cancel on PROOF, each {id, sha, failed: [job names]}. A run that
    is still going has a job that already FAILED (`failed_jobs`: {run id: [names]}, read from GitHub, never guessed)
    AND a newer run of main is waiting behind it. Its failure is what the bisect needs and is recorded first
    (record_failed); the rest of its queued jobs only hold the newer, good run back. Never on age or on a quiet run.
    `runs`: gh run list rows of main, newest first, with databaseId."""
    out = []
    for i, r in enumerate(runs):
        if r.get("event") == "pull_request" or r.get("status") not in LIVE:
            continue
        failed = list(failed_jobs.get(r.get("databaseId")) or [])
        newer_waits = any(x.get("event") != "pull_request" and x.get("status") in LIVE for x in runs[:i])
        if failed and newer_waits:
            out.append({"id": r.get("databaseId"), "sha": r.get("headSha", ""), "failed": failed})
    return out


def _failed_path():
    from ..core import settings
    return Path(settings.state_root()) / "state" / "main-red" / "cancelled-after-failure.json"


def failed_shas():
    """-> the commits whose main run was cancelled after a recorded failure (judge counts them red)."""
    try:
        d = json.loads(_failed_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return set(d) if isinstance(d, dict) else set()


def record_failed(entries, now=None):
    """Write the failed job names of each run BEFORE it is cancelled, so the red outlives the cancel. -> True when saved.
    `now`: the caller's time (stored when given; this function reads no clock)."""
    path = _failed_path()
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    saved = saved if isinstance(saved, dict) else {}
    for e in entries:
        saved[e["sha"]] = {"failed": e["failed"], "run": e["id"], "at": now}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(list(saved.items())[-200:]), indent=1), encoding="utf-8")
    except OSError:
        return False
    return all(e["sha"] in failed_shas() for e in entries)


def cancel_rest(gh, runs=None, supersede=None, now=None):
    """G18.11 round 2: record, then hand each run rest_to_cancel names to the ONE canceller, ghact.supersede (it checks
    its own proof again). -> [run ids cancelled]. A record that cannot be written cancels nothing; a `refused` result is
    not an error: the run goes on and ends red by itself (its failed job stays recorded either way).
    `supersede`: (run id, repo) -> result row, for tests."""
    runs = runs if runs is not None else gh._json(
        "run", "list", "-R", gh.slug, "--workflow", WORKFLOW, "--branch", "main", "--limit", "30", "--json",
        "databaseId,status,conclusion,headSha,event") or []
    failed = {}
    for r in runs:
        if r.get("status") in LIVE and r.get("event") != "pull_request":
            jobs = (gh._json("run", "view", str(r["databaseId"]), "-R", gh.slug, "--json", "jobs") or {}).get("jobs") or []
            failed[r["databaseId"]] = [j.get("name", "") for j in jobs if j.get("conclusion") in RED]
    todo = rest_to_cancel(runs, failed)
    if not todo or not record_failed(todo, now):
        return []
    if supersede is None:
        from ..github import ghact
        supersede = ghact.supersede
    done = []
    for e in todo:
        try:
            res = supersede(e["id"], gh.slug)
        except Exception:  # noqa: BLE001 - ghact.Stop: unreadable run; it ends red by itself
            continue
        if (res or {}).get("result") == "done":
            done.append(e["id"])
    return done


def bisect(merges, verdicts):
    """Pure (G12.5): find the one merge of a red batch that broke main, by halving. `merges`: the batch, oldest first, each
    {pr, sha, full}; the commit before it is green and the last one is red. `verdicts`: {sha: 'green'|'red'} from main
    runs that finished on exactly that commit (a batch skips most). -> {culprit: pr} when it is known, else {test: pr, sha}
    = the merge whose run (or a fix job's check) tells the most; {} when the batch is empty. Only the culprit goes back."""
    def v(m):
        return verdicts.get(m.get("full") or m.get("sha"), "") or verdicts.get(m.get("sha", ""), "")
    lo, hi = -1, len(merges) - 1                      # lo: last known green, hi: first known red
    if hi < 0:
        return {}
    for i, m in enumerate(merges):
        if v(m) == "green":
            lo = max(lo, i)
    for i in range(len(merges) - 1, -1, -1):
        if v(merges[i]) == "red" and i > lo:
            hi = i
    while hi - lo > 1:
        mid = (lo + hi) // 2
        return {"test": merges[mid]["pr"], "sha": merges[mid].get("full") or merges[mid]["sha"], "left": hi - lo}
    return {"culprit": merges[hi]["pr"], "sha": merges[hi].get("full") or merges[hi]["sha"]}


FIX_MERGE = re.compile(r"^Merge pull request #(\d+) from [^/\s]+/fix/main-")


def fix_landed(messages):
    """Pure: the PR number of a `fix/main-*` branch merged after the newest red run, else 0 (commit messages)."""
    return next((int(m[1]) for m in (FIX_MERGE.match(str(x)) for x in reversed(list(messages))) if m), 0)


def _files_cache_path():
    from ..core import settings
    return Path(settings.state_root()) / "state" / "main-red" / "commit-files.json"


def _commit_files(gh, sha):
    """-> the file names of one commit. A commit never changes, so its list is asked of GitHub once and kept (a red
    range of 100 merges cost 100 calls on every keeper pass until main turned green)."""
    path = _files_cache_path()
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    if sha and sha in saved:
        return list(saved[sha])
    files = [f.get("filename", "") for f in ((gh._json("api", f"repos/{gh.slug}/commits/{sha}") or {}).get("files") or [])]
    if sha and files:
        saved[sha] = files
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(dict(list(saved.items())[-2000:])), encoding="utf-8")
            from ..core import heldfile
            heldfile.replace(tmp, path, reopen=False)
        except OSError:
            pass                                       # no saved answer: the next pass asks again, nothing breaks
    return files


NEWEST, FAR = 30, 200      # a green main is known from the newest runs; how long a red one is red needs the long list


def _judged(gh, most):
    """-> (the newest `most` runs as GitHub gave them, the same with the replaced ones marked, their verdict)."""
    runs = gh._json("run", "list", "-R", gh.slug, "--workflow", WORKFLOW, "--branch", "main", "--limit", str(most), "--json",
                    "status,conclusion,headSha,url,event,attempt,databaseId") or []
    marked = replaced.mark(runs, replaced.view_jobs(gh))     # G19.235: the newer run decides for a replaced one
    return runs, marked, judge([r for r in marked if r.get("event") != "pull_request"], failed_shas())


def read(gh):
    """-> judge() of main's runs, with `merges` when red. `gh`: fieldkit.method.train.GH.
    2026-12-31: 200 runs were read in every round, 3 MB and a program of a second on a slow laptop, to learn from the
    newest one that main is green. The long list is read only when the short one does not say green."""
    raw, runs, out = _judged(gh, NEWEST)
    if out["state"] != "green" and len(raw) >= NEWEST:
        raw, runs, out = _judged(gh, FAR)
    newest = list(map(dict, raw[:NEWEST]))                   # cancel_rest looks at the same list, not at a second one
    out["merges"], out["newest_runs"] = [], newest
    out.update(_failed_jobs_when_red(gh, runs, out))        # also when no green run is among the last 200
    if out["state"] == "red" and out["last_green"]:
        cmp_ = gh._json("api", f"repos/{gh.slug}/compare/{out['last_green']}...{out['first_red']}") or {}
        for c in cmp_.get("commits") or []:
            msg = (c.get("commit") or {}).get("message", "")
            if not MERGE.search(msg.split("\n")[0]) and not BATCH.match(msg.split("\n")[0]):
                continue
            files = _commit_files(gh, c.get("sha", ""))
            for n in prs_of(msg):
                out["merges"].append({"pr": n, "sha": c.get("sha", "")[:8], "full": c.get("sha", ""),
                                      "plan_only": plan_only(files)})
        seen = {r["headSha"]: ("green" if r["conclusion"] == "success" else "red") for r in runs
                if r.get("event") != "pull_request" and r.get("status") == "completed"
                and r.get("conclusion") in ("success", *RED)}
        out["bisect"] = bisect(out["merges"], seen)
        if out["pending"] and out.get("newest_red"):
            after = gh._json("api", f"repos/{gh.slug}/compare/{out['newest_red']}...main") or {}
            out["fix_landed"] = fix_landed((c.get("commit") or {}).get("message", "") for c in after.get("commits") or [])
            # G18.47: a newer head is on main while its run is pending: its result decides, not the old red
            out["newer_head"] = bool(after.get("commits"))
    return out


def _failed_jobs_when_red(gh, runs, out):
    return {"failed_jobs": failed_jobs_of(gh, runs, out["newest_red"])} if out["state"] == "red" else {}


def failed_jobs_of(gh, runs, sha):
    """-> the names of EVERY failed job of the newest red run of main (G19.174, 2026-12-26: a repair of one red test
    merged at 04:40 and the second failed job, the fast-path e2e, stood unread until 06:55). None = NOT CHECKED: no run
    of that commit was found, or GitHub did not answer. A cancelled run counts here because judge() names one as the
    newest red only on a recorded failure (cancel_rest)."""
    rid = next((r.get("databaseId") for r in runs if r.get("headSha") == sha and r.get("event") != "pull_request"
                and r.get("conclusion") in (*RED, "cancelled")), None)
    if not rid:
        return None
    try:
        data = gh._json("run", "view", str(rid), "-R", gh.slug, "--json", "jobs")
    except Exception:  # noqa: BLE001 - GitHub did not answer this one question; the rest of the red is still told
        return None
    if not data:
        return None
    return sorted(j.get("name", "") for j in data.get("jobs") or [] if j.get("conclusion") in RED)


def later_red(r):
    """Pure: did a newer commit fail too? Then the first red may be repaired already and the newest may have another
    cause (2026-12-22: #2339 broke main at 10:05 and was repaired by #2366; the red of 11:51 came from #2343, while this
    tool still named #2339 as the one to take back)."""
    return bool(r.get("newest_red")) and r["newest_red"] != r.get("first_red")


def _bisect_line(b, later=False):
    if b.get("culprit") and later:
        return [f"culprit of the FIRST red: #{b['culprit']} ({b['sha'][:8]}); newer code failed too, so nothing goes back by itself"]
    if b.get("culprit"):
        return [f"culprit: #{b['culprit']} ({b['sha'][:8]}): only this one goes back"]
    if b.get("test"):
        return [f"bisect: check #{b['test']} ({b['sha'][:8]}) next ({b['left']} merges still in doubt)"]
    return []


RECORD_OS = {"ubuntu-latest": "Linux", "windows-latest": "Windows", "macos-latest": "macOS"}


def records_of(jobs, attempt=1):
    """Pure: -> the saved record of each failed test machine, by the name tests.yml uploads it under. The record is
    kept when the run log is not (2026-12-29 00:55: GitHub refused the log of a red run of main twice and the failed
    test stood unnamed for an hour; the record named the one test file that machine ran)."""
    found = (re.fullmatch(r"shard \(([\w.-]+), (\d+)\)", j or "") for j in jobs or [])
    return [f"test-pass-{RECORD_OS[m.group(1)]}-{m.group(2)}-attempt-{attempt}" for m in found if m and m.group(1) in RECORD_OS]


def _record_line(r):
    """-> the line that says how to name the failed test without the run log, [] when no test machine failed."""
    recs = records_of(r.get("failed_jobs"), int(r.get("newest_attempt") or 1))
    run = re.search(r"/actions/runs/(\d+)", r.get("newest_url") or "")
    if not recs or not run:
        return []
    return ["log refused or empty? read the failed machine's saved record, never ask for the log twice: "
            f"gh run download {run.group(1)} -n {recs[0]} -D FOLDER (reuse.json files_run = the test files it ran, "
            "proof.json nodes = the tests that passed; the one missing failed)"
            + (f"; other failed machines: {', '.join(recs[1:])}" if recs[1:] else "")]


def _kept_line(r):
    """G19.535 step 5: -> the line that names the kept output of the failed jobs (any workflow, any system), read BEFORE
    the run log; [] when no job failed or the run is unknown."""
    run = re.search(r"/actions/runs/(\d+)", r.get("newest_url") or "")
    if not r.get("failed_jobs") or not run:
        return []
    return [f"read the kept output of the failed jobs FIRST, the run log second: gh run download {run.group(1)} "
            f"--pattern 'output-*' --pattern 'fieldkit-pytest-*' -D FOLDER (one file per script, the whole output; "
            f"the failed test's name and error stand in it)"]


def _failed_line(r):
    """-> the line of the failed jobs, [] when `r` does not carry them (a state that was not read from GitHub)."""
    if "failed_jobs" not in r:
        return []
    jobs = r["failed_jobs"]
    if jobs is None:
        return ["failed jobs: NOT CHECKED (GitHub did not answer); read them with `gh run view`"]
    if not jobs:
        return ["failed jobs: GitHub names none in this red run (it can fail before a job starts); open the run"]
    return [f"failed jobs of the newest red run ({len(jobs)}), each one is yours to read: " + "; ".join(jobs)]


def describe(r):
    if r["state"] != "red":
        return [f"main: {r['state'].upper()}" + (" (a run is in progress)" if r["pending"] else "")]
    who = ", ".join(f"#{m['pr']} ({m['sha']})" + (" plan files only" if m.get("plan_only") else "")
                    for m in rank(r.get("merges") or [])) or "no pull request merge in the range"
    return [f"main: RED since {r['first_red'][:8]} (last green {r['last_green'][:8] or 'not in the last 200 runs'})",
            f"batch: commits {r['last_green'][:8] or '?'}..{r['first_red'][:8]}, {len(r.get('merges') or [])} merge(s)",
            f"broken by one of: {who}", *_bisect_line(r.get("bisect") or {}, later_red(r)), r["url"],
            *_failed_line(r), *_kept_line(r), *_record_line(r),
            *([f"read this one FIRST, the newest red ({r['newest_red'][:8]}); the first red may be repaired already and a "
               f"later merge may be the cause: {r.get('newest_url', '')}"] if later_red(r) else [])]


def brief(r, plan):
    return ("# main is red: fix it\n\nREAL QUESTION: main must be green again, with the cause fixed and tested.\n\n" + "\n".join(describe(r)) + "\n\n"
            "The pull requests ran only their own tests; the whole suite and e2e run on main. Read the failed jobs "
            "(`gh run view` on the address above, --log-failed), find which of the merges listed broke it, fix that in a "
            "branch named `fix/main-" + r["first_red"][:8] + "` (the fix of main goes on a branch of that name; the pre-push gate main-red only warns on a red main and never refuses a push) with a test, and push (`fieldkit ship push --auto`). If the fix is not clear, revert that one "
            "merge in a pull request instead. Check with `fk mainred`.\n"
            f"PLAN ITEM: {plan}\n")


ENDED = ("failed", "died", "blocked", "stopped")


def job_ended(rec, led):
    """Pure: did the fix job recorded in `rec` end without a fix on its way? A done job with a PR is in the train."""
    if not isinstance(rec, dict) or not rec.get("job") or led is None:
        return False
    t = led.get(rec["job"]) or {}
    return t.get("status") in ENDED or (t.get("status") == "done" and not t.get("pr"))


def job_running(rec, led):
    """Pure: does the ledger show the fix job of `rec` still running (started, or waiting for sign-in)? Proof, not a clock."""
    if not isinstance(rec, dict) or not rec.get("job") or led is None:
        return False
    return (led.get(rec["job"]) or {}).get("status") in ("started", "waiting-auth")


def due(r, seen, now, again_h, led=None, max_jobs=3):
    """Pure: is a (new) fix job due for this red? `seen`: {key: when started, or {at, job, n}}; `led`: the task ledger.
    -> the key, or ''. Due: a new streak; the streak's job ended (proof) and fewer than max_jobs ran; again_h passed.
    Never while a run is pending on code that already holds a merged fix/main-* PR: that run says whether it is fixed
    (2026-12-22: a job took one of four slots for a red whose fix had merged 15 minutes before). G18.47: nor while a
    newer head of main is pending: a red of a finished run that a newer commit may already cover waits for that run.
    G17.98: that wait ends on proof, a SECOND commit whose run finished red (later_red): the newer code did not cover
    it. 2026-12-23: with a merge every few minutes a newer head was always pending; main stood red from 10:03 to 11:20
    over two finished red runs on two commits and no fix job started. A merged fix (fix_landed) still holds the job."""
    if r["state"] != "red" or (r.get("pending") and (r.get("fix_landed") or (r.get("newer_head") and not later_red(r)))):
        return ""
    key = f"mainred:{r['last_green'][:12] or r['first_red'][:12]}"
    rec = seen.get(key)
    return key if rec is None else key if _again(rec, now, again_h, led, max_jobs) else ""


def _again(rec, now, again_h, led, max_jobs):
    """Pure: may a streak that already had a fix job get another? Never past max_jobs; at once when the ledger proves
    the last job ended; never while it runs or its fix waits in the train; only a job the ledger does not know
    (nothing to prove from) falls back to again_h."""
    at = rec.get("at", 0) if isinstance(rec, dict) else float(rec)
    n = rec.get("n", 1) if isinstance(rec, dict) else 1
    if n >= max_jobs:
        return False
    if job_ended(rec, led):
        return True
    if job_running(rec, led):                             # G14.47: 24 h never replaces a fix job that still runs
        return False
    job = rec.get("job") if isinstance(rec, dict) else None
    if job and led is not None and job in led:
        return False                                      # known and neither ended nor running: its fix is in the train
    return now - at >= again_h * 3600


def rerun_due(r, seen):
    """Pure: the newest red run of a NEW streak, first attempt, not re-run yet -> its run id, else ''.

    Never while a newer main run waits or runs: main's runs share one place in the queue, so a re-run of the old commit
    pushes the newest commit's waiting run out (2026-12-22: run 50935441351 was cancelled that way and the newest commit
    was never tested). The newer run answers the same question for the code that is on main now."""
    if r.get("pending"):
        return ""
    if r["state"] != "red" or r.get("newest_attempt", 1) > 1 or r.get("first_red") != r.get("newest_red"):
        return ""
    m = re.search(r"/actions/runs/(\d+)", r.get("newest_url") or "")
    return m.group(1) if m and f"rerun:{m.group(1)}" not in seen else ""


BATCH_SAME_MIN = 6        # G19.529 step 4: a batch red on main's job this close to main's red is main's fault


def batch_same_job(main_jobs, main_at, batches, window_s=BATCH_SAME_MIN * 60):
    """Pure: -> [(batch branch, [job names])] for each red batch that failed a job main failed too, within window_s of
    main's red (2026-12-28 20:33: a batch of 11 went red on the very job main had failed). `batches`: dicts with
    branch, jobs (failed job names) and at (epoch seconds). Names the job, never only the count."""
    mine = set(main_jobs or [])
    return [(b.get("branch", ""), sorted(mine & set(b.get("jobs") or []))) for b in batches or []
            if mine & set(b.get("jobs") or []) and abs(float(b.get("at", 0)) - float(main_at)) <= window_s]


def _say_batches(r, seen, ctx):
    """ONE line per red run of main when a red batch failed the same job within BATCH_SAME_MIN minutes."""
    sha = r.get("newest_red")
    same = batch_same_job(r.get("failed_jobs"), r.get("red_at", 0), r.get("batch_runs"))
    if not sha or not same or f"told:batch:{sha}" in seen:
        return
    seen[f"told:batch:{sha}"] = ctx["now"]
    ctx["wake"].append({"key": f"mainred-batch:{sha}", "state": "RED", "whole": True,
                        "line": f"main is red at {sha[:8]} and {len(same)} batch(es) went red within {BATCH_SAME_MIN} min "
                                "on the same job: " + "; ".join(f"{b} on {', '.join(j)}" for b, j in same),
                        "next": "fieldkit ci mainred; repair main first, the batches fail on its fault"})


def _say_failed_jobs(r, seen, ctx):
    """G19.174: ONE line to Zero per red run of main, with EVERY failed job, also while a fix job runs: a fix of one
    job does not repair the other (2026-12-26: the second failed job stood unread for two hours). A run GitHub did not
    answer for is said as NOT CHECKED, and once more when its jobs can be read."""
    sha = r.get("newest_red")
    if not sha or "failed_jobs" not in r:
        return
    key = f"run:{sha}" + (":unread" if r["failed_jobs"] is None else "")
    if f"told:{key}" in seen or f"told:run:{sha}" in seen:
        return
    seen[f"told:{key}"] = ctx["now"]
    ctx["wake"].append({"key": f"mainred-jobs:{key}", "state": "RED", "whole": True,
                        "line": f"main is red at {sha[:8]}; " + _failed_line(r)[0],
                        "next": "fieldkit ci mainred; read each failed job, one fix may not cover them all"})


def _said_red(r, cfg, seen, ctx):
    """G12.2: main red for over said_after_min (15) with no fix job started: ONE line to Zero per streak (2026-12-19/20:
    main was red 7 h and nobody was told). Said only; the fix job rule below acts. A green main forgets the streak."""
    key = f"since:{r.get('first_red') or ''}"
    if r["state"] != "red":
        for k in [k for k in seen if str(k).startswith(("since:", "told:"))]:
            seen.pop(k)
        return
    _say_failed_jobs(r, seen, ctx)
    _say_batches(r, seen, ctx)
    t0 = seen.setdefault(key, ctx["now"])
    if ctx["now"] - t0 < float(cfg.get("said_after_min", 15)) * 60 or f"told:{key}" in seen:
        return
    if any(isinstance(v, dict) and v.get("job") for k, v in seen.items() if str(k).startswith("mainred:")):
        return                                              # a fix job exists: its own report is the news
    seen[f"told:{key}"] = ctx["now"]
    ctx["wake"].append({"key": f"mainred-said:{key}", "state": "RED",
                        "line": f"main has been red for {int((ctx['now'] - t0) / 60)} min and no fix job is running ({describe(r)[0]})",
                        "next": "fieldkit ci mainred; the keeper starts the fix job when a slot is free"})


def _remember_failures(p, r, st):
    """G12.2: the test ids main failed on while red, kept (never more than 20 streaks): a PR red only because main was
    red waits for the green main (`waits_for_main`)."""
    if r["state"] != "red" or not r.get("newest_red") or not hasattr(p, "failed_log"):
        return
    book = st.setdefault("main_failed", {})
    if book.get(r["newest_red"]):
        return
    try:
        from . import strikes
        named = sorted(strikes.failed_tests(p.failed_log(r["newest_red"])))[:200]
    except Exception:  # noqa: BLE001 - unreadable log: nothing recorded, the PR keeps its own red
        return
    book[r["newest_red"]] = named
    empty = [k for k in book if not book[k]]                # the log of a run still going names nothing: read again next round
    for k in empty + list(book)[:-20]:                      # (2026-12-22: 19 of 20 entries were empty for good)
        book.pop(k, None)


def fails_like_main(st, tests):
    """Pure: every failed test (a non-empty set) also failed on main while main was red."""
    theirs = {t for v in (st.get("main_failed") or {}).values() for t in v}
    return bool(tests) and set(tests) <= theirs


def waits_for_main(p, st, ctx, red):
    """-> (numbers of the red pull requests that wait for main, actions). No model, no comment, no alarm for them.
    `red`: the pull requests whose checks failed. One is held while main is red and it fails only what main fails;
    when main is green it is updated to the new main ONCE (a re-run of the old run would test the old main again).
    Red again after that: the failure is its own and the usual path takes it."""
    if "main_waits" in ctx:
        return ctx["main_waits"], []
    from ..lifecycle import keeper
    from . import strikes
    held, out, main = set(), [], (st.get("main") or {}).get("state")
    book, names = st.setdefault("main_waits", {}), st.setdefault("red_tests", {})
    heads, numbers = {x["headRefOid"] for x in red}, {str(x["number"]) for x in ctx["prs"]}
    for k in [k for k in names if k not in heads]:
        names.pop(k)
    for k in [k for k in book if k not in numbers]:
        book.pop(k)                                         # a pull request that is closed is forgotten
    for pr in red:
        n, head = pr["number"], pr["headRefOid"]
        if main not in ("red", "green") or book.get(str(n), {}).get("sent"):
            continue
        seen = names.get(head) or {}
        if not seen.get("tests") and ctx["now"] - float(seen.get("at", 0)) >= 1800:    # no names: the run still goes, or its log has none
            seen = names[head] = {"at": ctx["now"], "tests": sorted(strikes.failed_tests(p.failed_log(head)))[:200]}
        if not fails_like_main(st, seen.get("tests")):
            book.pop(str(n), None)
            continue
        key = f"mainwait:{n}:{head}"
        if main == "red":
            if book.get(str(n), {}).get("head") != head:
                book[str(n)] = {"head": head}
                out.append(keeper._act("main_red", key, f"PR {n} fails only what main fails: it waits for main, no model needed"))
            held.add(n)
            continue
        ok, why = p.update_branch(n, head)
        book[str(n)] = {"head": head, "sent": ctx["stamp"]}
        out.append(keeper._act("main_red", key, f"PR {n} was red only because main was red: updated to the green main, its checks run again"
                               if ok else f"PR {n} was red only because main was red, and the update to the green main FAILED ({why[:100]})", bool(ok)))
        if ok:
            held.add(n)
    ctx["main_waits"] = held
    return held, out


def revert_target(r):
    """Pure (G12.5 item 3): the ONE merge to revert, or None. The bisect's culprit, else the only code merge in the red
    range (plan-only merges never turn main red). Two or more in doubt: no revert, the fix job reads the log.
    A plan-only merge never goes back, also when the halving names it: with one merge in the red range the halving
    names that merge whatever it changed (2026-12-26: four plan row files were taken back for a red they could not cause)."""
    b = r.get("bisect") or {}
    ms = r.get("merges") or []
    if b.get("culprit"):
        t = next((m for m in ms if m["pr"] == b["culprit"]), None)
        return None if t and t.get("plan_only") else t
    code = [m for m in ms if not m.get("plan_only")]
    return code[0] if len(code) == 1 else None


def outage(p, r):
    """-> the line that proves the newest red run of main is the runner's own outage (GitHub refused a request, its
    network or a mirror was down: strikes.infra, data in build/signatures/ci-infra.yaml), else ''. No merge caused such
    a red, so nothing is taken back for it; the re-run answers. An unreadable log is no proof: ''."""
    if not hasattr(p, "failed_log") or not r.get("newest_red"):
        return ""
    try:
        from . import strikes
        return strikes.infra(p.failed_log(r["newest_red"]))
    except Exception:  # noqa: BLE001 - GitHub did not give the log: no verdict, the usual path decides
        return ""


def rule_main_revert(p, r, ctx, seen):
    """One revert PR per red streak when the red range names one merge. [] when none or already done, never once
    newer code is red too (the fix job reads the newest red first) and never for a runner outage."""
    t = None if later_red(r) else revert_target(r)
    key = f"revert:{r['first_red']}"
    if not t or key in seen or not hasattr(p, "open_revert"):
        return []
    if outage(p, r):
        return []
    from ..lifecycle import keeper
    line = r.get("log_line") or f"main red since {r['first_red'][:8]}: {r.get('url', '')}"
    ok, why = p.open_revert(t["full"], t["pr"], line)
    seen[key] = ctx["now"]
    return [keeper._act("main_red", key, f"main red: revert PR of #{t['pr']} ({t['sha']}): {why}", bool(ok))]

def _say_cap_reached(r, seen, ctx, max_jobs):
    """G19.291 (W122): the fix jobs of a red streak are spent and main is still red: name the next actor ONCE per streak
    (the count stays a cost limit; no revert was possible, so Zero reads the log). No clock passes it."""
    if r["state"] != "red":
        return
    rec = seen.get(f"mainred:{r['last_green'][:12] or r['first_red'][:12]}")
    if not isinstance(rec, dict) or rec.get("n", 1) < max_jobs or job_running(rec, ctx.get("led")):
        return
    key = f"told:cap:{r['first_red']}"
    if key in seen:
        return
    seen[key] = ctx["now"]
    ctx["wake"].append({"key": f"mainred-cap:{r['first_red'][:8]}", "state": "RED", "whole": True,
                        "line": f"main is red since {r['first_red'][:8]} and its {max_jobs} fix jobs are spent; no single merge "
                                f"could be reverted. Zero is the next actor: read {r.get('url', '')}",
                        "next": "fieldkit ship status; then a revert pull request of the culprit or `fk queue retry`"})


def _rerun(p, r, rid, seen, ctx):
    from ..lifecycle import keeper
    seen[f"rerun:{rid}"] = ctx["now"]
    ok, _ids, why = p.rerun_failed(r["newest_red"])
    return [keeper._act("main_red", f"rerun:{rid}", f"main red at {r['newest_red'][:8]}: failed jobs re-run once "
                        f"(a pass on the same commit is a flake, not a fix job): {why}", bool(ok))]


def rerun_look(p, cfg, st, ctx):
    """What a resting keeper still does for a red main: the one re-run of its failed part, nothing else of the rule
    (the revert, the fix job and the words to Zero stay with the whole pass). 2026-12-28: main failed at 00:02 on a
    check that passed unchanged on the second attempt; the keeper rested, the re-run came at 00:26, and for those
    minutes only repair branches could be sent. -> the actions taken."""
    if not cfg.get("rerun_once", True) or not (hasattr(p, "main_state") and hasattr(p, "rerun_failed")):
        return []
    r = p.main_state()
    rid = rerun_due(r, st.setdefault("mainred", {}))
    return _rerun(p, r, rid, st["mainred"], ctx) if rid else []


def rule_main_red(p, cfg, st, ctx):
    """Keeper rule: one fix job per red streak of main."""
    from ..lifecycle import keeper
    if not hasattr(p, "main_state"):
        return []
    r = p.main_state()
    st["main"] = {"state": r["state"], "pending": r["pending"]}      # keeper.is_open: the timer stays on while main is open
    seen = st.setdefault("mainred", {})
    _said_red(r, cfg, seen, ctx)
    _remember_failures(p, r, st)
    if hasattr(p, "gh") and cfg.get("cancel_rest", True):      # G18.11: a failed run's queued rest never holds the good run back
        try:
            cancel_rest(p.gh(), runs=r.get("newest_runs"), now=ctx["now"])      # the list of a moment ago
        except Exception:  # noqa: BLE001 - gh missing or signed out: the next pass tries again
            pass
    rid = rerun_due(r, seen) if cfg.get("rerun_once", True) else ""
    if rid and hasattr(p, "rerun_failed"):                     # the one re-run comes BEFORE a revert: a pass on the same
        return _rerun(p, r, rid, seen, ctx)                    # commit proves no merge broke main (2026-12-26)
    if cfg.get("revert_one", True) and r["state"] == "red" and not r["pending"]:
        got = rule_main_revert(p, r, ctx, seen)
        if got:
            return got
    mj = int(cfg.get("max_jobs_per_streak", 3))
    key = due(r, seen, ctx["now"], float(cfg.get("again_h", 24)), ctx.get("led"), mj)
    if not key:
        _say_cap_reached(r, seen, ctx, mj)
        return []
    old = seen.get(key)
    n = (old.get("n", 1) + 1) if isinstance(old, dict) else (2 if old else 1)
    bp = keeper._brief_dir() / f"{key.replace(':', '-')}.md"
    bp.write_text(brief(r, cfg.get("plan", "G12.6")), encoding="utf-8")
    kw = {"model": cfg["model"]} if cfg.get("model") else {}
    act = keeper._start(p, "main_red", key, bp, f"fix job {n} for red main: {describe(r)[1]}", ctx, again=True, **kw)
    m = re.search(r"task (T-[\w-]+)", act.get("what", ""))
    if act["ok"]:
        seen[key] = {"at": ctx["now"], "job": m.group(1) if m else "", "n": n}
    elif old is not None:
        seen[key] = old                                    # refused or no slot: the record stays, the next pass tries again
    return [act]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit ci mainred", description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".", help="a checkout of the repository to ask about")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--cancel-rest", action="store_true",
                    help="cancel the queued rest of a main run that already has a failed job while a newer run waits "
                         "(the failure is recorded first; on proof only)")
    a = ap.parse_args(argv)
    from . import train
    if a.cancel_rest:
        try:
            gone = cancel_rest(train.GH(a.repo))
        except Exception as e:  # noqa: BLE001 - gh missing or signed out
            print(f"main: NOT READ ({str(e)[:200]})")
            return 1
        print(f"cancelled {len(gone)} main run(s) that had a failed job and a newer run waiting: {gone}" if gone
              else "nothing to cancel: no live main run has a failed job with a newer run waiting")
        return 0
    try:
        r = read(train.GH(a.repo))
    except Exception as e:  # noqa: BLE001 - gh missing or signed out
        print(f"main: NOT READ ({str(e)[:200]})")
        return 1
    r.pop("newest_runs", None)                             # GitHub's raw rows, for the keeper step only
    print(json.dumps(r, indent=1) if a.json else "\n".join(describe(r)))
    if r["state"] == "red" and not a.json:
        print("NEXT: the keeper starts one fix job (fieldkit keeper tick); or fix it now")
    return 3 if r["state"] == "red" else 0
