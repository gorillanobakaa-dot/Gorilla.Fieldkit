"""G11.17: the jobs the cable started on THIS computer, and how the other side lists and stops them.

`link.start_session` writes ~/.fieldkit/link/jobs/<job>/job.json (agent, PID and its start time, worktree, which
station asked). The listener answers two verbs with it:
  task-list   read-only: every job here, alive or not (`fieldkit task status --on PEER`)
  task-stop   cable only: stop ONE job by its id, through the agent's adapter (lifecycle/jobadapters.py): polite stop,
              grace, forced kill of what is left by PID; the branch and the worktree are kept; the evidence goes back.
              A job another station started is refused unless the owner ordered the stop (and that is logged).
"""
import json
import time
from pathlib import Path


def jobs_dir():
    from . import link
    return link.home() / "jobs"


def record(jobd, agent, pid, worktree, from_host, task="", now=None):
    """Write job.json for a job the listener just started. -> the record. Never raises."""
    start = None
    try:
        import psutil
        start = psutil.Process(int(pid)).create_time()
    except Exception:  # noqa: BLE001 - gone already or a test double: the stop then trusts the PID alone
        pass
    rec = {"id": Path(jobd).name, "task": task or "", "agent": agent, "pid": int(pid), "pid_started": start,
           "worktree": str(worktree or ""), "from_host": from_host or "", "status": "started",
           "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))}
    try:
        (Path(jobd) / "job.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    except OSError:
        pass
    return rec


def all_jobs(root=None):
    out = []
    for f in sorted((Path(root) if root else jobs_dir()).glob("*/job.json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def find(job_id, root=None):
    """-> the job whose id or task id is job_id, or None."""
    for j in all_jobs(root):
        if job_id and job_id in (j.get("id"), j.get("task")):
            return j
    return None


def _save(j, root=None):
    try:
        ((Path(root) if root else jobs_dir()) / j["id"] / "job.json").write_text(json.dumps(j, indent=1), encoding="utf-8")
    except OSError:
        pass


def alive(j):
    try:
        import psutil
        p = psutil.Process(int(j.get("pid") or 0))
        s = j.get("pid_started")
        return s is None or abs(p.create_time() - float(s)) <= 1.0
    except Exception:  # noqa: BLE001
        return False


def mark_deaths(root=None, now=None, alive_fn=None):
    """G14.35: a job recorded as started whose process is gone and that was not stopped on purpose DIED. Say so in its
    record (status died, once) and return the newly dead, so a listing reports it instead of leaving it silent."""
    dead = []
    for j in all_jobs(root):
        if j.get("status") == "started" and not (alive_fn or alive)(j):
            j.update(status="died", died=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)))
            _save(j, root)
            dead.append(j)
    return dead


def list_verb(req=None, root=None):
    import socket
    died = [j["id"] for j in mark_deaths(root)]
    rows = [dict(j, alive=alive(j)) for j in all_jobs(root)]
    return {"ok": True, "host": socket.gethostname(), "jobs": rows, "died": died}


def stop_verb(req, root=None, stop_fn=None, log=None):
    """Answer `task-stop`. -> {"ok", "evidence", "host"} or {"ok": False, "error"}."""
    import socket
    from ..lifecycle import jobadapters
    jid = str(req.get("job") or "")
    j = find(jid, root)
    if not j:
        return {"ok": False, "error": f"no job {jid!r} on {socket.gethostname()} (fieldkit task status --on PEER lists them)"}
    asker = str(req.get("from_host") or "")
    if j.get("from_host") and asker and j["from_host"] != asker and not req.get("owner_order"):
        return {"ok": False, "error": f"job {j['id']} was started by {j['from_host']}, not by {asker}: refused "
                                      "(only the owner may order it: --owner-order at a real terminal)"}
    if log:
        log(f"task-stop {j['id']} from {asker}" + (" (owner order)" if req.get("owner_order") else ""))
    ev = (stop_fn or jobadapters.stop)(j)
    if ev.get("ok"):
        j.update(status="stopped", stopped=time.strftime("%Y-%m-%d %H:%M:%S"), stopped_by=asker)
        _save(j, root)
    return {"ok": bool(ev.get("ok")), "evidence": ev, "host": socket.gethostname(),
            **({} if ev.get("ok") else {"error": ev.get("why")})}
