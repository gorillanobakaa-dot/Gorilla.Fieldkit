"""A main run that a newer commit replaced is no verdict (plan row G19.235).

What happened (2026-12-27, run 52087875470): one end-to-end job was cancelled at "Set up job", the two summary jobs
`test (os)` failed only because of it, and newer commits on main had their own runs. No test failed, yet every reader
called main red. A run is "replaced" only when all of this holds: a job was cancelled, nothing else failed (a summary
job that only repeats the cancel does not count), and a newer push run exists on a newer head. The newer run decides.
A failed test stays red. Jobs that cannot be read stay red.
"""
import json
import time

from fieldkit.github import ghcore

PUSHES = (None, "", "push", "merge_group")
MAINS = (None, "", "main", "master")
FINE = ("success", "skipped", "neutral")
SETUP_STEPS = frozenset({"Set up job"})                          # a cancel here: the job never began its work
VERDICT_STEPS = frozenset({"every shard of this OS passed"})     # tests.yml: the step only repeats other jobs' results
# a step cut off in the middle counts too: a test that hangs until the job's time limit ends "cancelled", and is red
BROKEN = ("failure", "timed_out", "cancelled")
READS, SECONDS = 40, 20         # per reader: runs asked about, and time; the rest stay red and a later pass reads them


def _first(d, *keys):
    return next((d[k] for k in keys if d.get(k)), None)


def _id(run):
    return int(_first(run, "id", "databaseId") or 0)


def _sha(run):
    return _first(run, "headSha", "sha", "head_sha")


def _branch(run):
    return _first(run, "branch", "headBranch", "head_branch")


def _same(a, b):
    """Two values that differ only when both are known."""
    return not a or not b or a == b


def _later(run, other):
    """Is `other` a push run of the same workflow for a newer head? Run ids grow with time."""
    return (other.get("event") in PUSHES and _id(other) > _id(run) > 0
            and bool(_sha(run)) and bool(_sha(other)) and _sha(other) != _sha(run)
            and _same(run.get("repo"), other.get("repo")) and _same(_branch(run), _branch(other))
            and _same(_first(run, "workflowName", "workflow", "name"), _first(other, "workflowName", "workflow", "name")))


def newer_head(run, runs):
    return any(_later(run, r) for r in runs or [])


def _failed_steps(job):
    return {s.get("name") for s in job.get("steps") or [] if s.get("conclusion") in BROKEN}


def _explained(job):
    """Is this job's end explained by a cancel alone?"""
    end = job.get("conclusion")
    if end == "cancelled":
        return _failed_steps(job) <= SETUP_STEPS
    if end == "failure":
        return bool(_failed_steps(job)) and _failed_steps(job) <= VERDICT_STEPS
    return end in FINE


def cancel_only(jobs):
    jobs = jobs or []
    return any(j.get("conclusion") == "cancelled" for j in jobs) and all(_explained(j) for j in jobs)


def replaced(run, newer_runs, jobs):
    """-> True when `run` says nothing about main: cancelled jobs, no real failure, and a newer head has its own run."""
    return (run.get("conclusion") in ("failure", "cancelled") and run.get("event") in PUSHES
            and newer_head(run, newer_runs) and cancel_only(jobs))


def _candidate(run, runs):
    return (run.get("conclusion") == "failure" and run.get("event") in PUSHES and _branch(run) in MAINS
            and newer_head(run, runs))


def mark(runs, jobs_of, label="replaced"):
    """-> `runs` in the same order, each replaced main run with conclusion `label`. Newest runs are read first."""
    out = list(runs or [])
    for i in sorted(range(len(out)), key=lambda i: -_id(out[i])):
        if _candidate(out[i], out) and replaced(out[i], out, jobs_of(out[i])):
            out[i] = dict(out[i], conclusion=label)
    return out


def _file(slug, run):
    attempt = _first(run, "attempt", "run_attempt") or 1
    return ghcore.state_dir() / "replaced" / f"{str(slug).replace('/', '__')}-{_id(run)}-{attempt}.json"


def _load(f):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save(f, jobs):
    """A finished run never changes, so what was read once is kept: only names, results and the failed steps."""
    small = [{"name": j.get("name"), "conclusion": j.get("conclusion"),
              "steps": [{"name": s.get("name"), "conclusion": s.get("conclusion")} for s in j.get("steps") or []
                        if s.get("conclusion") in BROKEN]} for j in jobs]
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(small), encoding="utf-8")
    except OSError:
        pass


def _keeping(slug_of, fetch):
    """-> jobs_of(run): from disk, else from GitHub (at most READS times and for SECONDS), else None."""
    left, until = [READS], []

    def jobs_of(run):
        f = _file(slug_of(run), run)
        got = _load(f)
        until[:] = until or [time.monotonic() + SECONDS]
        if got is not None or not left[0] or time.monotonic() > until[0]:
            return got
        left[0] -= 1
        got = fetch(slug_of(run), run)
        if got:
            _save(f, got)
        return got or None
    return jobs_of


def api_jobs(gh, repo=None):
    """For a ghcore reader."""
    return _keeping(lambda run: repo or run.get("repo"),
                    lambda slug, run: ghcore.run_jobs(gh, slug, _id(run), _first(run, "attempt", "run_attempt") or 1))


def view_jobs(gh):
    """For method/train.GH."""
    def fetch(slug, run):
        try:
            return (gh._json("run", "view", str(_id(run)), "-R", slug, "--json", "jobs") or {}).get("jobs")
        except Exception:  # noqa: BLE001 - GitHub did not answer: not known, the red stands
            return None
    return _keeping(lambda run: gh.slug, fetch)
