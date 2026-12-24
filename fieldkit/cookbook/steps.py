"""Walking a cookbook procedure one step at a time (plan P53 Stage C, row C2).

    next(project, procedure)   -> the step to do now: the first one, or the `next` of the last step whose check passed
    done(project, procedure)   -> runs that step's check; exit 0 records it and names the following step, anything
                                  else records the failure and gives NO next step (a failing check stops the procedure)

Progress is a journal per project and procedure (`state/cookbook/<project>.<procedure>.jsonl`, or
$FIELDKIT_COOKBOOK_STATE), one JSON row per event, so an agent that comes back later, or a different agent, continues
where the last one stopped. The values given with --set (a version, a branch) are kept in the journal and reused."""
import json
import os
import subprocess
import time
from pathlib import Path

from fieldkit import proc as fkproc

from ..core import settings
from . import pending, registry, schema


class CookbookError(Exception):
    """A request that cannot be answered (no cookbook, no procedure, a missing value). The message says why."""


def state_dir():
    """One journal for every checkout of this computer: a release begun in one worktree goes on in another."""
    return Path(os.environ.get("FIELDKIT_COOKBOOK_STATE") or settings.state_root(registry.ROOT) / "state" / "cookbook")


def path_of(project, root=None):
    return Path(root or registry.PROJECTS) / project / "cookbook.yaml"


def load(project, root=None):
    f = path_of(project, root)
    if not f.is_file():
        raise CookbookError(f"no cookbook for {project} ({f.as_posix()} is missing; `fieldkit cookbook new {project}`)")
    doc = schema.load(f)
    bad = schema.problems(doc, project)
    if bad:
        raise CookbookError(f"the cookbook of {project} is not valid: " + "; ".join(bad[:3]))
    return doc


def _journal(project, pid):
    return state_dir() / f"{project}.{pid}.jsonl"


def history(project, pid):
    f = _journal(project, pid)
    if not f.is_file():
        return []
    rows = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _write(project, pid, row):
    f = _journal(project, pid)
    f.parent.mkdir(parents=True, exist_ok=True)
    row = dict(row, at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    with f.open("a", encoding="utf-8") as h:
        h.write(json.dumps(row) + "\n")
    return row


def values(project, pid, given=None):
    """-> the --set values of this run: the journal's, then the ones given now (they win and are recorded)."""
    have = {}
    for r in history(project, pid):
        if r.get("event") == "reset":
            have = {}
        have.update(r.get("values") or {})
    if given:
        new = {k: v for k, v in given.items() if have.get(k) != v}
        have.update(given)
        if new:
            _write(project, pid, {"event": "values", "values": new})
    return have


def _in_use(doc, project, pid):
    """-> the procedure, or a refusal: no such procedure, or one nobody should use any more."""
    proc = schema.procedure(doc, pid)
    if not proc:
        names = ", ".join(p["id"] for p in doc["procedures"] if not p.get("deprecated"))
        raise CookbookError(f"{project} has no procedure {pid} (it has: {names})")
    if proc.get("deprecated"):
        raise CookbookError(f"{project} {pid} is not to be used any more: {proc['deprecated']}")
    return proc


def where(project, pid, root=None):
    """-> (doc, procedure, the step to do now or None when the procedure is finished, the last failure or None)."""
    doc = load(project, root)
    proc = _in_use(doc, project, pid)
    cur, failed = proc["steps"][0]["id"], None
    for r in history(project, pid):
        if r.get("event") == "reset":
            cur, failed = proc["steps"][0]["id"], None
        elif r.get("event") in ("done", "skipped") and r.get("step") == cur:
            cur, failed = (schema.step(proc, cur) or {}).get("next"), None
        elif r.get("event") == "failed" and r.get("step") == cur:
            failed = r
    return doc, proc, (schema.step(proc, cur) if cur else None), failed


def view(project, pid, given=None, root=None):
    """-> a dict for `cookbook next`: the step with its commands filled from the values (unfilled ones stay {name})."""
    doc, proc, s, failed = where(project, pid, root)
    vals = values(project, pid, given)
    out = {"project": project, "procedure": pid, "title": proc["title"], "finished": s is None, "values": vals}
    if s is None:
        out["next"] = None
        return out
    n = [x["id"] for x in proc["steps"]].index(s["id"]) + 1
    filled = {}
    for k in ("run", "check"):
        try:
            filled[k] = schema.fill(s[k], vals)
        except KeyError:
            filled[k] = s[k]
    missing = sorted({m for k in ("run", "check") for m in schema.PARAM.findall(s[k])} - set(vals))
    out.update(step=s["id"], number=n, of=len(proc["steps"]), does=s["does"], say=s.get("say"), run=filled["run"],
               check=filled["check"], systems=s["systems"], after=s["next"],
               missing={m: doc["params"][m] for m in missing}, failed=(failed or {}).get("why"))
    return out


def run_check(cmd, cwd=None, timeout=900):
    """-> (exit code, the last lines of its output). The one place a cookbook check runs."""
    try:
        r = fkproc.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout, moving=True)
    except subprocess.TimeoutExpired:
        return 124, f"the check made no progress for {timeout} s"
    except OSError as e:
        return 127, str(e)
    tail = "\n".join(((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-8:])
    return r.returncode, tail


def done(project, pid, step_id=None, given=None, cwd=None, timeout=900, root=None, runner=None, probe_runner=None):
    """Run the check of the step to do now. -> the view dict plus ok, rc, output. A failing check records the failure
    and returns no next step; the procedure stays at this step until its check passes."""
    v = view(project, pid, given, root)
    if v["finished"]:
        return dict(v, ok=True, rc=0, output="the procedure is already finished", ran=None)
    if step_id and step_id != v["step"]:
        raise CookbookError(f"the step to do now is {v['step']}, not {step_id} (`fieldkit cookbook next {project} {pid}`)")
    if v["missing"]:
        need = ", ".join(f"--set {k}=..." for k in v["missing"])
        raise CookbookError(f"step {v['step']} needs a value first: {need}")
    step = schema.step(schema.procedure(load(project, root), pid), v["step"])
    off = step.get("offline")
    if off and not pending.probe({"probe": off["probe"]}, runner=probe_runner):
        # The one device this step needs does not answer: skip it, say so, and save the work for the keeper.
        # A device that answers but fails the check is a real failure and stops the procedure below.
        vals = v["values"]
        ver = vals.get("v", "")
        item = pending.add(f"{project}.{pid}.{ver or 'x'}.{v['step']}", off["device"], off["probe"],
                           schema.fill(off["brief"], vals) if all(k in vals for k in schema.PARAM.findall(off["brief"])) else off["brief"],
                           off["note"], project, ver)
        _write(project, pid, {"event": "skipped", "step": v["step"], "why": "device-offline", "device": off["device"],
                              "pending": item["id"]})
        nxt = view(project, pid, None, root)
        return dict(nxt, ok=True, rc=0, output=f"skipped: device-offline ({off['device']} does not answer); pending {item['id']}: {off['note']}",
                    ran=off["probe"], done_step=v["step"], skipped="device-offline", pending=item["id"])
    rc, tail = (runner or run_check)(v["check"], cwd=cwd, timeout=timeout)
    if rc != 0:
        _write(project, pid, {"event": "failed", "step": v["step"], "rc": rc, "why": tail[-400:], "check": v["check"]})
        return dict(v, ok=False, rc=rc, output=tail, ran=v["check"], after=None)
    _write(project, pid, {"event": "done", "step": v["step"], "check": v["check"]})
    nxt = view(project, pid, None, root)
    return dict(nxt, ok=True, rc=0, output=tail, ran=v["check"], done_step=v["step"])


def reset(project, pid, root=None):
    where(project, pid, root)       # refuses an unknown project or procedure
    return _write(project, pid, {"event": "reset"})
