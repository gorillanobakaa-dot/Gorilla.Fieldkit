"""G11.17: one registry for the jobs of every coding agent (agent_jobs.yaml): installed or not, how a job's processes
are found, and how it is stopped (owner order 2026-12-10, scope M-e06da794).

`fieldkit task start|stop|status`, here and `--on PEER`, and `fieldkit peers link stop JOB` all come here. A stop is by
the job's recorded PID only: the polite stop first, a grace period, then a forced kill of what is still alive, each PID
re-checked against its start time so a reused PID is never killed. The list is written down before the first signal
(state/lifecycle/stops.jsonl), and a list that reaches the desktop itself is refused whole. The job's branch and worktree are kept. An agent
with no entry is `no-adapter` (a finding, exit 3), one whose program is missing is `not-installed`, one with no safe
stop is `unsupported` with the reason. Windows, Linux and macOS alike (psutil).
"""
import json
import os
import shutil
import signal
import sys
import time
from pathlib import Path


from ..core import contain
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).with_name("agent_jobs.yaml")
SAME_START_S = 1.0          # a PID whose start time differs by more than this is another process (reused PID)


def load(path=None):
    """-> {"defaults": {...}, "agents": {name: {...}}} from agent_jobs.yaml."""
    d = load_yaml(Path(path or DATA).read_text(encoding="utf-8")) or {}
    return {"defaults": d.get("defaults") or {}, "agents": d.get("agents") or {}}


def adapter(agent, data=None):
    """-> the agent's entry merged over the defaults, or None when the registry has no entry for it."""
    data = data or load()
    row = (data["agents"] or {}).get(str(agent or ""))
    if row is None:
        return None
    return dict(data["defaults"], **row, name=str(agent))


def installed(ad, which=shutil.which, find_path=None):
    """-> True when one of the adapter's programs is found (PATH, then agentfind's install folders)."""
    if ad.get("name") == "generic":
        return True
    for exe in ad.get("detect") or []:
        if which(exe):
            return True
    if ad.get("finder"):
        if find_path is None:
            from ..peers import agentfind
            find_path = agentfind.find_path
        try:
            return bool(find_path(ad["finder"]))
        except Exception:  # noqa: BLE001 - a finder that fails finds nothing
            return False
    return False


def status(agent, data=None, which=shutil.which, find_path=None):
    """-> {"agent", "state": installed|not-installed|unsupported|no-adapter, "why"}."""
    ad = adapter(agent, data)
    if ad is None:
        return {"agent": agent, "state": "no-adapter",
                "why": f"agent_jobs.yaml has no entry for {agent!r}: add one (detect, pids, stop) before its jobs run"}
    if not installed(ad, which, find_path):
        return {"agent": agent, "state": "not-installed",
                "why": f"{ad.get('title', agent)}: none of {ad.get('detect') or [ad.get('finder')]} is on this computer"}
    if ad.get("stop") == "none":
        return {"agent": agent, "state": "unsupported", "why": str(ad.get("unsupported") or "no stop method")}
    return {"agent": agent, "state": "installed", "why": ad.get("title", agent)}


# ---- processes ------------------------------------------------------------------------------------------------------

def procs():
    """-> [{"pid", "ppid", "pgid", "cwd", "name", "start"}] of every process this account can read."""
    out = []
    for info in contain.process_table(["pid", "ppid", "name", "create_time", "cwd"]):
        cwd = info.get("cwd") or ""                    # "" for another user's process or one that just ended
        pgid = None
        if hasattr(os, "getpgid"):
            try:
                pgid = os.getpgid(info["pid"])
            except OSError:
                pass
        out.append({"pid": info["pid"], "ppid": info.get("ppid"), "pgid": pgid, "cwd": cwd,
                    "name": info.get("name") or "", "start": info.get("create_time")})
    return out


def _inside(cwd, wt):
    if not (cwd and wt):
        return False
    c, w = os.path.normcase(os.path.realpath(cwd)), os.path.normcase(os.path.realpath(wt))
    return c == w or c.startswith(w.rstrip(os.sep) + os.sep)


def _children(rows):
    """-> {pid: [its children]}. A program older than the one it names as parent is not its child: Windows keeps the
    number of a parent that ended and gives that number to a new program. On 2026-12-24 a small console window of a job
    could own number 972, once the parent of wininit: the stop of one job then meant 305 of the 370 programs."""
    born, kids = {r["pid"]: r.get("start") for r in rows}, {}
    for r in rows:
        mine, parent = r.get("start"), born.get(r.get("ppid"))
        if mine is not None and parent is not None and mine < parent - SAME_START_S:
            continue
        kids.setdefault(r.get("ppid"), []).append(r["pid"])
    return kids


def _started(job):
    """-> when the recorded process was born, in psutil's seconds, or None (a record of Linux ticks is not seconds)."""
    born = job.get("born") or {}
    return job.get("pid_started") or (born.get("create_time") if born.get("how") == "psutil" else None)


def job_pids(job, ad, rows, me=None):
    """-> ({pid: start}, [kept names]) of the job: its PID, the PID's descendants and process group, and whatever
    works inside its own worktree; never by name, never this process or its parent, never a `keep` program."""
    me = me or {os.getpid(), os.getppid()}
    pid = int(job.get("pid") or 0)
    wt = job.get("worktree") or ""
    keep = {k.lower() for k in ad.get("keep") or []}
    by = {r["pid"]: r for r in rows}
    found = set()
    reused = False
    if pid and pid in by:
        start = _started(job)
        if start is None or abs(float(by[pid]["start"] or 0) - float(start)) <= SAME_START_S:
            found.add(pid)                                  # the recorded PID, only if it is still that process
        else:
            reused = True                                   # PID and its group id now belong to another process
    kids = _children(rows)
    todo = list(found)
    while todo:
        for c in kids.get(todo.pop(), []):
            if c not in found:
                found.add(c)
                todo.append(c)
    for r in rows:
        # a live process group keeps its id from reuse, so a reparented worker of the job is still found by it
        if (pid and not reused and r.get("pgid") == pid) or _inside(r.get("cwd"), wt):
            found.add(r["pid"])
    kept = []
    out = {}
    for p in sorted(found - me):
        r = by.get(p) or {}
        name = str(r.get("name") or "").lower()
        if name in keep or name.rsplit(".", 1)[0] in keep:
            kept.append(f"{r.get('name')} (PID {p})")
            continue
        out[p] = r.get("start")
    return out, kept


def _desktop(found, ad, rows):
    """-> the names of the person's own desktop in the list. No job starts these, so the list is wrong, not the desktop."""
    never = {n.lower() for n in ad.get("never") or []}
    return sorted({r["name"] for r in rows if r["pid"] in found and str(r["name"]).lower() in never})


def _write_down(ev, found, rows):
    """What will be stopped, on disk before the first signal: a wrong stop can close the program that ordered it."""
    from . import tasks
    names = {r["pid"]: r.get("name") for r in rows}
    line = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "job": ev["job"], "agent": ev["agent"],
            "stops": [[p, names.get(p), found[p]] for p in sorted(found)]}
    with open(tasks.state_dir() / "stops.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def _refusal(found, ad, rows):
    """-> why this list is not stopped, "" when it may be."""
    desktop = _desktop(found, ad, rows)
    return desktop and (f"the list of {len(found)} programs holds {', '.join(desktop)}, which no job starts: "
                        "nothing was stopped") or ""


def _soft(pid):
    if sys.platform == "win32":
        from fieldkit import proc as fkproc
        fkproc.run(["taskkill", "/PID", str(pid)], capture_output=True, text=True, timeout=30)
    else:
        os.kill(pid, signal.SIGTERM)


def _start_of(pid):
    """-> the start time of a live process, None when it is gone or a zombie (ended, waiting for its parent)."""
    import psutil
    try:
        p = psutil.Process(pid)
        if contain.is_zombie(p):
            return None
        return p.create_time()
    except Exception:  # noqa: BLE001 - gone
        return None


def _hard(pid):
    import psutil
    psutil.Process(pid).kill()


def stop(job, data=None, rows=None, soft=_soft, hard=_hard, start_of=_start_of, sleep=time.sleep, grace=None):
    """Stop the job record (`pid`, `pid_started`, `worktree`, `agent`). -> the evidence:
    {"ok", "state", "agent", "why", "pids", "signalled", "killed", "left", "kept", "grace_s", "kept_worktree"}."""
    agent = job.get("agent") or "generic"
    ad = adapter(agent, data)
    ev = {"agent": agent, "pids": [], "signalled": [], "killed": [], "left": [], "kept": [],
          "kept_worktree": job.get("worktree") or "", "job": job.get("id") or ""}
    if ad is None:
        return dict(ev, ok=False, state="no-adapter",
                    why=f"agent_jobs.yaml has no entry for {agent!r}; nothing was stopped")
    if ad.get("stop") == "none":
        return dict(ev, ok=False, state="unsupported", why=str(ad.get("unsupported") or "no stop method"))
    g = float(ad.get("grace_s", 10) if grace is None else grace)
    rows = procs() if rows is None else rows
    found, kept = job_pids(job, ad, rows)
    ev.update(pids=sorted(found), kept=kept, grace_s=g)
    if not found:
        return dict(ev, ok=True, state="gone", why="no process of this job is alive")
    wrong = _refusal(found, ad, rows)
    if wrong:
        return dict(ev, ok=False, state="refused", why=wrong)
    _write_down(ev, found, rows)

    def same(p):
        s = start_of(p)
        return s is not None and (found[p] is None or abs(float(s) - float(found[p])) <= SAME_START_S)

    for p in sorted(found):
        try:
            soft(p)
            ev["signalled"].append(p)
        except Exception:  # noqa: BLE001 - already gone
            pass
    left = [p for p in found if same(p)]
    for _ in range(int(g * 4)):
        if not left:
            break
        sleep(0.25)
        left = [p for p in left if same(p)]
    for p in left:
        if not same(p):                                     # ended, or its PID now belongs to another process
            continue
        try:
            hard(p)
            ev["killed"].append(p)
        except Exception:  # noqa: BLE001
            pass
    left = list(ev["killed"])
    for _ in range(20):                                     # a killed process takes a moment to leave the table
        left = [p for p in left if same(p)]
        if not left:
            break
        sleep(0.25)
    ev["left"] = left
    ok = not ev["left"]
    return dict(ev, ok=ok, state="stopped" if ok else "left", why=_what_happened(ev))


def _what_happened(ev):
    return (f"{len(ev['signalled'])} signalled, {len(ev['killed'])} force-killed after {ev['grace_s']:g} s"
            + (f", {len(ev['left'])} still alive" if ev["left"] else "")
            + (f"; kept {', '.join(ev['kept'])}" if ev["kept"] else ""))


def evidence_line(ev):
    """One line for the person: what was stopped and what was kept."""
    head = {"stopped": "STOPPED", "gone": "ALREADY GONE", "left": "NOT FULLY STOPPED", "unsupported": "UNSUPPORTED",
            "no-adapter": "NO ADAPTER", "not-installed": "NOT INSTALLED"}.get(ev.get("state"), "REFUSED")
    wt = f"; branch and worktree kept: {ev['kept_worktree']}" if ev.get("kept_worktree") else ""
    return f"{head} {ev.get('job') or ''} ({ev.get('agent')}): {ev.get('why')}{wt}".replace("  ", " ")


def check(data=None, names=None):
    """-> problems: every agent the choice menu or the link can start has an adapter, and every adapter is whole."""
    data = data or load()
    if names is None:
        names = set()
        try:
            c = load_yaml(Path(__file__).with_name("choice.yaml").read_text(encoding="utf-8")) or {}
            names |= set((c.get("agents") or {}).keys())
        except OSError:
            pass
        from ..peers import agentfind
        names |= set(agentfind.AGENTS)
    out = [f"no adapter for {n!r} in agent_jobs.yaml" for n in sorted(names) if n not in data["agents"]]
    for n, row in sorted(data["agents"].items()):
        ad = dict(data["defaults"], **(row or {}))
        if ad.get("stop") not in ("terminate", "none"):
            out.append(f"{n}: stop must be terminate or none, not {ad.get('stop')!r}")
        if ad.get("stop") == "none" and not ad.get("unsupported"):
            out.append(f"{n}: stop none needs the reason in `unsupported`")
        if ad.get("pids") != "tree":
            out.append(f"{n}: pids must be tree")
    return out


def main(argv=None):
    """fieldkit task adapters [--json]: the registry, each agent's state on this computer, and its problems."""
    import json
    argv = list(argv or [])
    data = load()
    rows = [status(n, data) for n in data["agents"]]
    probs = check(data)
    if "--json" in argv:
        print(json.dumps({"agents": rows, "problems": probs}, indent=1))
    else:
        for r in rows:
            print(f"{r['agent']:<18} {r['state']:<14} {r['why']}")
        for p in probs:
            print(f"FAIL {p}")
        print("NEXT: " + ("add the missing adapter to fieldkit/lifecycle/agent_jobs.yaml" if probs else
                          "fieldkit task stop ID [--on PEER]"))
    return 3 if probs else 0
