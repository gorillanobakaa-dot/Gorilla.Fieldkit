# Version: 1.0.0 · updated 26-10-22-14-00
"""One budgeted agent job that ends in a checkpoint, never in lost work (long horizon step 1; DESIGN.md 1, 2, 0b, 5).

Owner, 2026-10-22: "stopped halfway. Re-running it from scratch wastes money and time on context the agent never
lost." The night run's job 2 hit its 40-turn cap after 31 min, mid-mutate, and left nothing committed.

    run_job(job_dir, brief, cwd, budget, ...) -> {status, rc, ...}
      status done              the run ended on its own (rc 0)
             paused-resumable  a budget ran out (turns, wall, dollars) more than max_continuations times, the rate
                               limit outlasted its backoff, or a usage window is closed past max_sleep: rc 75
             failed            a real failure (a crash or an API error) after its fallback chain: rc 3

Every non-success end first checkpoints: HANDOFF.md (the model's own kept, the harness's facts appended) + a WIP
commit on refs/heads/wip/<job> (checkpoint.py; HEAD, index and branch untouched). Then the fallback chain for that
end decides (validated names; the defaults below are DESIGN.md section 5's):

    budget_exhausted  resume_session_if_fresh -> resume_from_checkpoint -> handoff_inbox   (max_continuations, 3)
    rotate            the session crossed the ROTATE line (fieldkit rotate): a NEW session from the checkpoint, never
                      --resume of the old one; past max_rotations (5, "rotate" in fieldkit.local.json) -> handoff_inbox
    rate_limit        backoff (retry-after honored, exponential + jitter, capped) -> pause_and_inbox
    usage_limit       wait_window (sleep until the reset; the checkpoint says paused_until for a supervisor)
    failed            one_fix_run (a fresh session from the checkpoint, told what broke) -> handoff_inbox
"""
import json
import os
import random
import time
from pathlib import Path

from . import budget as bud
from . import checkpoint as ck

DEFAULT_FALLBACK = {
    "budget_exhausted": ["resume_session_if_fresh", "resume_from_checkpoint", "handoff_inbox"],
    "rate_limit": ["backoff", "pause_and_inbox"],
    "usage_limit": ["wait_window", "pause_and_inbox"],
    "failed": ["one_fix_run", "handoff_inbox"],
}
KNOWN = {"resume_session_if_fresh", "resume_from_checkpoint", "handoff_inbox", "backoff", "wait_window",
         "pause_and_inbox", "one_fix_run", "switch_model"}
BACKOFF_BASE, BACKOFF_CAP, BACKOFF_TRIES = 30, 900, 6
MAX_SLEEP = 8 * 3600                 # longer usage pauses end the call; the supervisor resumes after paused_until
SLEEP_CHUNK = 60                     # sleeping is done in chunks so a STOP file or a heartbeat is seen


def check_fallback(fb):
    """-> list of problems (empty = valid). switch_model needs a model: {"switch_model": NAME}."""
    out = []
    for event, chain in (fb or {}).items():
        if event not in DEFAULT_FALLBACK:
            out.append(f"fallback event '{event}' is not one of {sorted(DEFAULT_FALLBACK)}")
            continue
        for a in chain or []:
            name = next(iter(a)) if isinstance(a, dict) else a
            if name not in KNOWN:
                out.append(f"fallback '{event}': unknown action '{name}' (known: {sorted(KNOWN)})")
            if name == "switch_model" and not (isinstance(a, dict) and a.get("switch_model")):
                out.append(f"fallback '{event}': switch_model needs a model name")
    return out


def _chain(fb, event):
    return list((fb or {}).get(event) or DEFAULT_FALLBACK[event])


def _names(chain):
    return [next(iter(a)) if isinstance(a, dict) else a for a in chain]


def _model_in(chain):
    return next((a["switch_model"] for a in chain if isinstance(a, dict) and a.get("switch_model")), None)


def resume_prompt(brief, job_dir, job_id, cp, mode):
    wip = cp.get("wip") or {}
    where = f" and snapshotted at git ref {wip['ref']} ({wip['sha'][:12]})" if wip.get("ok") else ""
    if mode == "session":
        return (f"Continue job {job_id} where you stopped ({cp.get('last_end')}). Do not start over: first re-read "
                f"{Path(job_dir) / 'HANDOFF.md'}, then carry on with the brief.")
    fix = (f"\nThe last attempt ended in a failure ({cp.get('last_end')}): find the cause first, fix it, then carry on. "
           "Do not weaken a check to make it pass.") if cp.get("fixing") else ""
    return (f"You are continuing job {job_id}; an earlier session stopped ({cp.get('last_end')}). Do NOT start over. "
            f"Read {Path(job_dir) / 'HANDOFF.md'} and {Path(job_dir) / 'CHECKPOINT.json'} first: the work so far is in "
            f"the working tree{where}.{fix}\n\nThe original brief:\n{brief}")


def first_prompt(brief, job_dir, job_id, b):
    return (f"{brief}\n\n---\nHarness (job {job_id}): your budget per session is {b['turns']} turns, "
            + (f"{int(b['wall_minutes'])} min wall time" if b["wall_minutes"] else "no time limit") + (f", ${b['cost_usd']:.2f}" if b.get("cost_usd") else "") +
            f". At 80 % you must write {Path(job_dir) / 'HANDOFF.md'} (done / next / blockers / commands that worked / "
            "evidence) and commit your work in progress on your branch; the harness then lets you carry on. If a "
            "session ends before the job is done, the next one starts from that HANDOFF.md, so keep it current at "
            "every milestone (tests green, a commit, before a long command).")


def _sleep_until(t, sleep, now, stop_file, say):
    while now() < t:
        if stop_file and Path(stop_file).exists():
            return False
        sleep(min(SLEEP_CHUNK, max(0.0, t - now())))
    return True


def run_job(job_dir, brief, cwd, say=print, **kw):
    """One job (a runbook step, a goal's job) under the one run guard (2026-10-26): observation and the safe reclaim
    only; a STOP (free RAM under the floor after reclaiming) waits up to 10 minutes, then fails the job with why."""
    import functools
    from ..core import preflight
    return preflight.call(f"job {kw.get('job_id') or Path(job_dir).name}", "job",
                          functools.partial(_run_job, job_dir, brief, cwd, say=say, **kw), say=say, wait_s=600,
                          refused=lambda why: _queue_refused(job_dir, why, now=kw.get("now") or time.time))


REFUSED_RETRY_S = 600
REFUSED_RETRY_MAX_S = 2400            # 10, 20, 40 minutes, then 40 for as long as memory stays short


def refused_retry_s(tries):
    """Back-off of the memory wait: 10 min, doubling, at most 40 min (long horizon: a queue, never a drop)."""
    return min(REFUSED_RETRY_S * (2 ** max(0, int(tries))), REFUSED_RETRY_MAX_S)


def _queue_refused(job_dir, why, now=time.time):
    """Memory stayed under the floor for the whole wait: the job queues (paused-resumable, paused_until 10 min ahead,
    which _run_job honors), it is never dropped (long horizon: limits queue)."""
    cp = ck.load(job_dir)
    tries = int(cp.get("refused_tries", 0))
    wait = refused_retry_s(tries)
    text = f"waits for memory (retry in {wait // 60} min): {why}"
    cp.update(status="paused-resumable", paused_until=now() + wait, pause_why=text[:200], refused_tries=tries + 1,
              last_end=text[:200])
    ck.save(job_dir, cp)
    return {"status": "paused-resumable", "rc": bud.EXIT_PAUSED, "why": text, "checkpoint": cp}


def _run_job(job_dir, brief, cwd, budget=None, job_id=None, max_continuations=3, fallback=None, model=None,
             claude=None, sleep=time.sleep, now=time.time, say=print, inbox_add=None, stop_file=None,
             max_sleep=MAX_SLEEP, on_spend=None, max_rotations=None):
    """Run (or resume) one job to done, paused-resumable or failed. Every attempt is recorded in CHECKPOINT.json."""
    from . import hardlines
    if claude is None:
        from .run import claude
    if inbox_add is None:
        from .inbox import add as inbox_add
    stop_file = stop_file or hardlines.STOP_FILE
    d = Path(job_dir)
    d.mkdir(parents=True, exist_ok=True)
    job_id = job_id or d.name
    b = bud.merge(budget)
    if max_rotations is None:
        from ..tokens import rotate
        max_rotations = int(rotate.config()["max_rotations"])
    problems = check_fallback(fallback)
    if problems:
        return {"status": "failed", "rc": 2, "why": "; ".join(problems)}
    cp = ck.load(d)
    if cp.get("status") == "done":
        return {"status": "done", "rc": 0, "why": "already done", "checkpoint": cp}
    cp.setdefault("start_head", ck.head(cwd) if ck.is_repo(cwd) else None)
    cp.update(job=job_id, cwd=str(cwd), budget=b)
    rate_tries = 0
    use_model = model or cp.get("model")
    while True:
        if Path(stop_file).exists():
            cp["status"] = "paused-resumable"
            cp["last_end"] = "the owner's STOP file"
            ck.save(d, cp)
            return {"status": "paused-resumable", "rc": bud.EXIT_PAUSED, "why": "STOP file", "checkpoint": cp}
        if (cp.get("paused_until") or 0) > now():
            wait = cp["paused_until"] - now()
            if wait > max_sleep:
                ck.save(d, cp)
                return {"status": "paused-resumable", "rc": bud.EXIT_PAUSED, "checkpoint": cp,
                        "why": f"paused until {time.strftime('%Y-%m-%d %H:%M', time.localtime(cp['paused_until']))}"}
            say(f"    {job_id}: waiting {int(wait // 60)} min ({cp.get('pause_why')})")
            if not _sleep_until(cp["paused_until"], sleep, now, stop_file, say):
                continue
        cp.pop("paused_until", None)
        mode, sid = ck.resume_mode(cp, now(), ck.session_context(cp.get("session_id"), cp=cp))
        if mode == "session" and "resume_session_if_fresh" not in _names(_chain(fallback, "budget_exhausted")):
            mode, sid = "checkpoint", None
        if cp.get("fixing") or cp.pop("rotate_next", None):
            mode, sid = "checkpoint", None          # a rotated session is never resumed: that is the monster
        prompt = first_prompt(brief, d, job_id, b) if mode == "start" else resume_prompt(brief, d, job_id, cp, mode)
        if cp.get("rows_left") and cp.pop("go_on", None):
            from ..lifecycle import batchrows
            prompt = batchrows.prompt(cp["rows_left"], job_id) + prompt
        t0 = now()
        bud.start(d, b, t0)
        say(f"    {job_id}: attempt {len(cp['attempts']) + 1} ({mode}{' ' + sid[:8] if sid else ''})")
        r = claude(prompt, cwd=str(cwd), max_turns=b["turns"], timeout=b["wall_minutes"] * 60 or None,
                   env_extra={"FIELDKIT_JOB_DIR": str(d)}, resume=sid, model=use_model)
        meter = bud._read(d / "meter.json")
        kind, detail = bud.classify(r, meter)
        res = r.get("result") if isinstance(r.get("result"), dict) else {}
        usd = res.get("total_cost_usd")
        # the agent program's own figure; missing or 0 (a killed run) = the meter's upper bound, less what a resumed session
        # had already counted. Some calls with no price (usd_at_most above usd): the larger of the two, never the known part
        before = float(cp.get("metered") or 0) if mode == "session" else 0.0
        cp["metered"] = max(float(bud.spent(meter) or 0), before)
        measured = cp["metered"] - before
        some_unpriced = float(meter.get("usd_at_most") or 0) > float(meter.get("usd") or 0) + 1e-9
        charged = max(float(usd or 0), measured) if some_unpriced else float(usd or 0) or measured
        if charged and on_spend:
            on_spend(charged, job_id)
        cp["session_id"] = res.get("session_id") or cp.get("session_id")
        cp["ended_at"] = now()
        cp["attempts"].append({"mode": mode, "end": kind, "detail": detail[:300], "rc": r.get("rc"),
                               "seconds": r.get("seconds"), "turns": res.get("num_turns"), "usd": usd, "usd_charged": charged,
                               "calls": meter.get("calls"), "at": time.strftime("%Y-%m-%d %H:%M:%S")})
        cp["last_end"] = f"{kind}: {detail[:200]}"
        cp.pop("fixing", None)                      # the fix run is one attempt; fix_used stops a second one
        if kind == "success":
            from ..lifecycle import batchrows
            cp["said"] = f"{cp.get('said', '')}\n{res.get('result') or detail}"[-20000:]      # detail is cut at 300
            todo = batchrows.go_on(brief, cp["said"], cp.get("rows_left"), job_id)
            if todo:
                cp.update(rows_left=todo, go_on=True, status="paused-resumable", last_end=f"{len(todo)} rows left")
                ck.handoff(d, cwd, job_id, cp["last_end"], cp["said"], since=t0, wip={}, start_head=cp.get("start_head"))
                ck.save(d, cp)
                say(f"    {job_id}: {len(todo)} rows have no outcome yet; it goes on with {todo[0]}")
                continue
            cp["status"] = "done"
            cp["result"] = detail
            ck.save(d, cp)
            return {"status": "done", "rc": 0, "why": detail, "checkpoint": cp}
        # every other end: the checkpoint first
        wip = ck.wip_commit(cwd, d, job_id, f"{kind}: {detail[:120]}")
        cp["wip"] = wip
        ck.handoff(d, cwd, job_id, f"{kind}: {detail}", str(res.get("result", "") or r.get("stdout", "")),
                   since=t0, wip=wip, start_head=cp.get("start_head"))
        say(f"    {job_id}: {kind} - checkpoint written" + (f", WIP {wip['sha'][:12]}" if wip.get("ok") else ""))
        if kind == "rate_limit":
            chain = _names(_chain(fallback, "rate_limit"))
            if "backoff" in chain and rate_tries < BACKOFF_TRIES:
                ra = bud.retry_after(detail)
                delay = ra if ra else min(BACKOFF_CAP, BACKOFF_BASE * 2 ** rate_tries) * (0.5 + random.random() / 2)
                rate_tries += 1
                cp.update(paused_until=now() + delay, pause_why=f"rate limited, backoff {rate_tries}/{BACKOFF_TRIES}")
                ck.save(d, cp)
                continue
            if _model_in(_chain(fallback, "rate_limit")) and use_model != _model_in(_chain(fallback, "rate_limit")):
                use_model = cp["model"] = _model_in(_chain(fallback, "rate_limit"))
                rate_tries = 0
                ck.save(d, cp)
                continue
            cp.update(status="paused-resumable", paused_until=now() + 1800, pause_why="rate limited past the backoff")
            ck.save(d, cp)
            inbox_add(f"job {job_id}: rate limited past its backoff", f"{detail[:300]}; resumable from {d}",
                      kind="paused")
            return {"status": "paused-resumable", "rc": bud.EXIT_PAUSED, "why": "rate limit", "checkpoint": cp}
        rate_tries = 0
        if kind == "usage_limit":
            t, how = bud.reset_at(detail, now())
            cp.update(paused_until=t + 60, pause_why=f"usage window closed; reopens {time.strftime('%Y-%m-%d %H:%M', time.localtime(t))} ({how})")
            cp["status"] = "paused-resumable"
            ck.save(d, cp)
            if "wait_window" in _names(_chain(fallback, "usage_limit")):
                continue
            return {"status": "paused-resumable", "rc": bud.EXIT_PAUSED, "why": cp["pause_why"], "checkpoint": cp}
        if kind == "rotate":
            cp["rotations"] = cp.get("rotations", 0) + 1
            cp["status"] = "paused-resumable"
            if cp["rotations"] <= max_rotations:
                cp["rotate_next"] = True
                ck.save(d, cp)
                say(f"    {job_id}: session rotated ({cp['rotations']}/{max_rotations}), a fresh one starts from "
                    "HANDOFF.md")
                continue
            ck.save(d, cp)
            inbox_add(f"job {job_id}: rotated {cp['rotations']} times", f"{detail[:200]}. Every fresh session "
                      f"crossed the ROTATE line again: the job is too big for one session. HANDOFF.md in {d}",
                      kind="handoff", files=[str(d / "HANDOFF.md")])
            return {"status": "paused-resumable", "rc": bud.EXIT_PAUSED, "why": f"rotate x{cp['rotations']}",
                    "checkpoint": cp}
        if kind in ("turns", "wall", "budget"):
            cp["continuations"] = cp.get("continuations", 0) + 1
            chain = _names(_chain(fallback, "budget_exhausted"))
            resumable = {"resume_session_if_fresh", "resume_from_checkpoint"} & set(chain)
            if resumable and cp["continuations"] <= max_continuations:
                cp["status"] = "paused-resumable"
                ck.save(d, cp)
                continue
            cp["status"] = "paused-resumable"
            ck.save(d, cp)
            if "handoff_inbox" in chain:
                inbox_add(f"job {job_id}: budget exhausted {cp['continuations']} times",
                          f"{kind}: {detail[:200]}. Resumable: HANDOFF.md in {d}; WIP {wip.get('ref', 'none')}",
                          kind="handoff", files=[str(d / "HANDOFF.md")])
            return {"status": "paused-resumable", "rc": bud.EXIT_PAUSED, "why": f"{kind} x{cp['continuations']}",
                    "checkpoint": cp}
        # crash / api_error: a real failure
        chain = _names(_chain(fallback, "failed"))
        if "one_fix_run" in chain and not cp.get("fix_used"):
            cp.update(fix_used=True, fixing=True, status="paused-resumable")
            ck.save(d, cp)
            continue
        cp["status"] = "failed"
        ck.save(d, cp)
        if "handoff_inbox" in chain:
            inbox_add(f"job {job_id}: failed", f"{kind}: {detail[:300]}. HANDOFF.md in {d}", kind="failed",
                      files=[str(d / "HANDOFF.md")])
        return {"status": "failed", "rc": 3, "why": f"{kind}: {detail}", "checkpoint": cp}
