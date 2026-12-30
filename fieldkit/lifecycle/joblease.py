"""One job runs once (bug I-59, owner 2026-12-11: "we can't afford to run some steps twice").

What went wrong: a job reported `blocked` a few seconds before its process exited, and the keeper resumed it in the
same worktree at its next tick. Two runners did the same rows (Stage D: T-20261211-005822 and T-20261211-012511), and
two sessions wrote in one folder (G11.36 batch 1: T-20261210-230449 resumed while its session ffcc84c6 still ran).

The fix is a lease: a small file per job in state/lifecycle/leases/, like a lock with a heartbeat (IT term: a lease
lock with liveness, the same idea as the Zero net's station lease).

    take(job, pid, ...)     the runner holds the job, its worktree and its brief. Refused (Held) while another live
                            lease holds any of the three; one whose process is gone is taken over and the takeover is logged
    holder(path)            the live lease whose worktree holds this path, or None (one writer per worktree)
    live(rec)               (True, why) while the process runs and the heartbeat is fresh

Live means: the process is alive on this computer AND its heartbeat is fresh. The heartbeat is the newest of the
lease's own beat, the job's log, the worker's own git and transcript files (watch.worker_activity) and its room lines.
A process on this computer that is alive keeps its lease; one with a time limit until that limit plus SLACK has passed
(the budget stops it by then), one without (wall 0) until its process ends or its PID belongs to another program
(jobpid: the birth time): a long command is not a death. A lease from another computer is live while its heartbeat is fresh.

Callers: `task start` and every resume (tasks.start), the keeper (through tasks.start), the login resume
(tasks.resume_waiting), and the tool router's PreToolUse hook (pretool: a second session writing in a held worktree
is refused, naming who holds it and since when). Every refusal and takeover is a line in leases.jsonl. Windows and
Linux: files and a pid check only, no lock daemon.
"""
import json
import os
import socket
import time
from pathlib import Path

from ..core import settings     # the hook asks holder() before every write: nothing heavier is loaded up here

STALE_MIN = 30                  # no heartbeat for this long: a lease from another computer is told "silent", never taken over (silent is not dead); not measured (G19.252): it only changes the word, never takes a lease
SLACK_MIN = 30                  # past wall + this a live pid on this computer is no longer this job's runner
KEEP_DAYS = 7                   # ended leases older than this are pruned at the next take
JOB_ENV = "FIELDKIT_JOB_DIR"    # set by the runbook for the job's own worker: state/autopilot/jobs/<task id>/<step>


class Held(ValueError):
    """Another live runner holds this job, its worktree or its brief; the message says who and since when."""


def lease_dir():
    d = settings.lifecycle_dir() / "leases"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _log_path():
    return settings.lifecycle_dir() / "leases.jsonl"


def log(kind, rec, why, now=None):
    """One line per refusal, takeover and release. Never raises."""
    try:
        line = {"at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "kind": kind,
                "job": rec.get("job"), "pid": rec.get("pid"), "worktree": rec.get("worktree", ""), "why": why[:300]}
        with open(_log_path(), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _norm(p):
    if not p:
        return ""
    s = os.path.normcase(os.path.abspath(str(p))).replace("\\", "/").rstrip("/")
    return s


def _mtime(p):
    try:
        return os.stat(p).st_mtime
    except (OSError, TypeError, ValueError):
        return 0.0


def _path(job):
    return lease_dir() / f"{job}.json"


def _swap_in(tmp, job):
    from ..core import heldfile
    heldfile.replace_quiet(tmp, _path(job))


def read(job):
    try:
        return json.loads(_path(job).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def all_leases():
    out = []
    try:
        files = sorted(lease_dir().glob("*.json"))
    except OSError:
        return out
    for f in files:
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def _alive_default(pid):
    from ..peers.peers import pid_alive
    return pid_alive(pid)


def _born(pid):
    from . import jobpid
    return jobpid.birth(pid) if pid else None

def heartbeat(rec):
    """-> the newest sign of life of the lease's runner (epoch s)."""
    seen = [float(rec.get("beat") or 0), float(rec.get("since") or 0), _mtime(rec.get("log"))]
    if rec.get("worktree"):
        try:
            from . import watch
            seen.append(watch.worker_activity({"worktree": rec["worktree"]}))
        except Exception:  # noqa: BLE001 - one sign less, never a crash
            pass
    return max(seen)


def _reported_ended(rec):
    """Does the task ledger say this job is over (its report came over the cable, or `fieldkit task report`)?"""
    try:
        from . import tasks
        return (tasks.ledger().get(rec.get("job")) or {}).get("status") in ("done", "failed")
    except Exception:  # noqa: BLE001 - an unreadable ledger proves nothing: held
        return False


def live(rec, now=None, alive=None, host=None):
    """-> (live?, why)."""
    if not rec or rec.get("released"):
        return False, "no lease"
    now = time.time() if now is None else now
    alive = alive or _alive_default
    here = (host or socket.gethostname()) == rec.get("host")
    beat = heartbeat(rec)
    if here and rec.get("pid"):
        try:
            running = alive(int(rec["pid"]))
        except (OSError, ValueError):
            running = True                               # unknown is held: never a second runner on a guess
        if not running:
            return False, f"process {rec['pid']} is gone"
        from . import jobpid
        if rec.get("born") is not None and jobpid.reused({"pid": rec["pid"], "born": rec["born"]}):
            return False, f"PID {rec['pid']} belongs to another program now: this job ended"
        # its own process, proven by its start time, holds the lease however long it works: a time limit ends the job
        # (its runner does that), never the lease of a job that runs. Only an old record without `born` goes by age.
        wall = 0 if rec.get("born") is not None else 120 if rec.get("wall") is None else int(rec["wall"])      # waiter
        if wall and now - float(rec.get("since") or now) > (wall + SLACK_MIN) * 60:
            return False, f"process {rec['pid']} runs past its wall budget plus {SLACK_MIN} min: not this job any more"
        return True, f"process {rec['pid']} runs"
    if now - beat > STALE_MIN * 60:
        if _reported_ended(rec):                         # proof, not silence: its own record says the job ended
            return False, f"job {rec.get('job')} is recorded as ended and {rec.get('host')} is silent"
        # a far process cannot be proven dead from here: silence is not death (docs/LONG-HORIZON-TIMERS.md). The lease
        # stays held; a waiter is told who holds it and since when (refusal).
        return True, (f"no heartbeat for {int((now - beat) / 60)} min on {rec.get('host')}: left held, "
                      "silent is not dead (its process cannot be checked from here)")
    return True, f"heartbeat {int((now - beat) / 60)} min ago"


def _since(rec):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(rec.get("since") or 0)))


def who(rec):
    s = f"job {rec.get('job')} (pid {rec.get('pid')}"
    if rec.get("session"):
        s += f", session {str(rec['session'])[:8]}"
    return s + f", on {rec.get('host')}, since {_since(rec)})"


def _inside(path, folder):
    p, f = _norm(path), _norm(folder)
    return bool(p and f) and (p == f or p.startswith(f + "/"))


def holders(job=None, worktree=None, brief_hash=None, now=None, alive=None, host=None):
    """-> [(lease, why live)] of every live lease that holds this job id, this worktree or this brief."""
    out = []
    for rec in all_leases():
        same = ((job and rec.get("job") == job) or (worktree and _norm(rec.get("worktree")) == _norm(worktree))
                or (brief_hash and rec.get("hash") == brief_hash))
        if not same:
            continue
        ok, why = live(rec, now, alive, host)
        if ok:
            out.append((rec, why))
    return out


def holder(path, now=None, alive=None, host=None):
    """-> the live lease whose worktree holds `path`, or None."""
    for rec in all_leases():
        if rec.get("worktree") and _inside(path, rec["worktree"]) and live(rec, now, alive, host)[0]:
            return rec
    return None


def refusal(rec, why, what="this job"):
    if rec.get("host") and rec["host"] != socket.gethostname():      # a far process cannot be looked at: name the way on
        return (f"ONE JOB RUNS ONCE: {what} is held by {who(rec)}: {why}. A second runner would do the same steps twice. "
                f"It is free when {rec['host']} reports the job. If that computer no longer runs it: fieldkit task report "
                f"{rec.get('job')} --status failed --note WHY, and the next start takes it over (logged)")
    return (f"ONE JOB RUNS ONCE: {what} is held by {who(rec)}: {why}. A second runner would do the same steps twice. "
            f"Wait for it (fieldkit task watch {rec.get('job')}), or once it is gone the lease is stale and the next "
            "start takes it over (logged)")


def legacy(worktree, now=None, alive=None, host=None):
    """A job started before leases existed left only its owner file (worktrees.own: <worktree>.json, the pid and the
    task). -> it as a lease record when that process still runs, else None."""
    if not worktree:
        return None
    try:
        own = json.loads(Path(str(worktree) + ".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not own.get("pid") or int(own["pid"]) <= 0:
        return None
    rec = {"job": own.get("task") or "?", "pid": own["pid"], "host": host or socket.gethostname(),
           "worktree": str(worktree), "since": _mtime(str(worktree) + ".json"), "wall": 24 * 60}
    if (time.time() if now is None else now) - rec["since"] > 86400:
        return None                                      # a day old: a recycled pid, not the job
    try:
        running = (alive or _alive_default)(int(own["pid"]))
    except (OSError, ValueError):
        running = True
    return rec if running else None


def check(job=None, worktree=None, brief_hash=None, now=None, alive=None, host=None):
    """Raise Held when a live lease holds any of them. -> the stale leases a take will replace."""
    old = legacy(worktree, now, alive, host)
    if old and not any(r.get("job") == old["job"] for r in all_leases()):
        log("refused", old, f"the worktree {worktree}: its job's process {old['pid']} runs (no lease: started before I-59)",
            now)
        raise Held(refusal(old, f"process {old['pid']} runs", f"the worktree {worktree}"))
    for rec, why in holders(job, worktree, brief_hash, now, alive, host):
        what = ("this job" if job and rec.get("job") == job else
                f"the worktree {worktree}" if worktree and _norm(rec.get("worktree")) == _norm(worktree) else
                "this brief")
        log("refused", rec, f"{what}: {why}", now)
        raise Held(refusal(rec, why, what))
    return [r for r in all_leases() if not r.get("released") and (
        (job and r.get("job") == job) or (worktree and _norm(r.get("worktree")) == _norm(worktree))
        or (brief_hash and r.get("hash") == brief_hash))]


def take(job, pid, worktree="", brief_hash="", log_file="", session="", wall=0, now=None, alive=None, host=None,   # waiter: 0 = no limit
         hold_brief=False):
    """Hold the job and its worktree (and its brief when hold_brief: a start with --again WHY runs a second job of
    one brief on purpose, in its own worktree). Raises Held. -> the lease, with "took_over": [the stale leases it
    replaced]."""
    now = time.time() if now is None else now
    stale = check(job, worktree, brief_hash if hold_brief else None, now, alive, host)
    for old in stale:
        _, why = live(old, now, alive, host)
        log("takeover", old, f"stale lease taken over by {job}: {why}", now)
        if old.get("job") != job:
            release(old.get("job"), now=now, why=f"taken over by {job}", quiet=True)
    rec = {"job": job, "pid": pid, "host": host or socket.gethostname(), "session": session or "",
           "worktree": str(worktree or ""), "hash": brief_hash or "", "log": str(log_file or ""),
           "wall": int(wall or 0), "born": _born(pid), "since": now, "beat": now,
           "took_over": [o.get("job") for o in stale if o.get("job") != job]}
    tmp = _path(job).with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    _swap_in(tmp, job)
    log("take", rec, f"held by pid {pid}", now)
    _prune(now)
    return rec


def beat(job, now=None, **more):
    """Renew the heartbeat (and fill in what was not known at take: the session, the log)."""
    rec = read(job)
    if not rec:
        return None
    rec["beat"] = time.time() if now is None else now
    rec.update({k: v for k, v in more.items() if v})
    tmp = _path(job).with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    _swap_in(tmp, job)
    return rec


def release(job, now=None, why="released", quiet=False):
    rec = read(job)
    if not rec:
        return None
    rec["released"] = time.time() if now is None else now
    rec["released_why"] = why
    try:
        _path(job).write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    except OSError:
        return None
    if not quiet:
        log("release", rec, why, now)
    return rec


def _prune(now):
    for rec in all_leases():
        end = float(rec.get("released") or 0) or float(rec.get("beat") or 0)
        if end and now - end > KEEP_DAYS * 86400 and not live(rec, now)[0]:      # a job of many days keeps its lease
            try:
                _path(rec["job"]).unlink()
            except (OSError, KeyError):
                pass


def job_of_env(env=None):
    """-> the task id of the job whose worker runs here (from FIELDKIT_JOB_DIR), or ''."""
    d = (env if env is not None else os.environ).get(JOB_ENV) or ""
    parts = Path(d).parts
    for p in reversed(parts):
        if p.startswith("T-"):
            return p
    return ""


def pretool(call, env=None, now=None, alive=None, host=None):
    """One writer per worktree: a write (edit tool or a git change) inside a worktree a live job holds, by a session
    that is not that job's own worker, is refused. -> the deny JSON or None. Fails open."""
    try:
        from ..zero import claims
        hits = claims.targets(call)
        if not hits:
            return None
        sid = call.get("session_id") or ""
        mine = job_of_env(env)
        for _, target in hits:
            rec = holder(target, now, alive, host)
            if not rec:
                continue
            if mine and mine == rec.get("job"):
                if sid and not rec.get("session"):
                    beat(rec["job"], now, session=sid)       # the worker's own session: known from its first write
                return None
            if sid and rec.get("session") == sid:
                return None
            reason = (f"ONE WRITER PER WORKTREE: {rec.get('worktree')} is held by {who(rec)}. A second session "
                      "writing there would redo or undo its work. Work in your own worktree (git worktree add "
                      f"../wt-NAME -b BRANCH origin/main), or wait for it: fieldkit task watch {rec.get('job')}")
            log("refused", rec, f"second writer, session {sid[:8] or '?'}", now)
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": reason}}
        return None
    except Exception:  # noqa: BLE001 - this hook never locks a session out on its own error
        return None


def lines(now=None):
    out = []
    for rec in all_leases():
        ok, why = live(rec, now)
        if rec.get("released"):
            continue
        out.append(f"{'LIVE ' if ok else 'STALE'} {rec.get('job')}  pid {rec.get('pid')}  {rec.get('worktree') or '-'}"
                   f"  since {_since(rec)}  ({why})")
    return out or ["no job leases"]
