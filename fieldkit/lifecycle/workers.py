"""Workers never reach the owner (plan G11.18; owner, 2026-12-10).

A worker is a session another session started (the desktop app's record says spawnedFrom) or a headless job
(FIELDKIT_AUTOPILOT=1). The Zero seat is never a worker. For a worker the tool hook refuses a question tool, a
question in the next-step box and a needs-you note, the Stop hook sends a closing question back once, and every
session it starts gets its coordinator and Zero in the brief. Each refusal is written down as a defect to fix.
"""
import json
import os
import time
from pathlib import Path

from . import nested
from .roles import kept


def zero_station():
    try:
        from ..zero import net
        return str((net.load_net().get("zero") or {}).get("station") or "")
    except Exception:  # noqa: BLE001 - no net here: no Zero to name
        return ""


def coordinator(session_id, recs=None, env=None):
    """-> the coordinator of this session when it is a worker (a local id, or "" when unknown), else None."""
    env = os.environ if env is None else env
    zero = nested._zero_cli() if recs is None else None
    if zero and str(session_id or "").startswith(zero):
        return None
    recs = nested.load_records() if recs is None else recs
    me = nested._by_cli(recs, session_id)
    parent = nested._parent(recs[me]) if me else None
    if parent:
        return parent
    return "" if env.get("FIELDKIT_AUTOPILOT") == "1" else None


def reason(boss):
    to = boss or "ZERO"
    return (f"WORKER SESSION: a worker never asks the owner (plan G11.18). Decide what you can, and send what you "
            f"cannot to your coordinator: fieldkit zero send --to {to} \"the question, one line\"; then go on with "
            "the rest and end without a question.")


def chain_lines(boss_of_child, zero):
    """What every started session's brief ends with."""
    return ("\n\n---\nYour coordinator: " + (boss_of_child or "the session that started you") +
            ". Zero: " + (zero or "see `fieldkit zero`") + ". Never ask the owner: send questions with "
            "`fieldkit zero send` to your coordinator, else to Zero.")


def log_defect(session_id, what, path=None, now=None, cause=""):
    """An attempt to interrupt the owner is a defect: one line, for the root cause."""
    try:
        if path is None:
            from ..core.settings import state_root
            path = state_root(Path(__file__).resolve().parents[2]) / "state" / "lifecycle" / "owner_interruptions.jsonl"
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)),
                                "session": str(session_id or ""), "what": kept(what, 300),
                                "cause": kept(cause, 300)}) + "\n")
    except OSError:
        pass                                           # the refusal stands without its note


def with_chain(call, recs=None, zero=None, env=None):
    """-> the start_session input with the chain appended to its brief, or None when there is nothing to add."""
    ti = call.get("tool_input") or {}
    prompt = str(ti.get("prompt") or "")
    if not str(call.get("tool_name") or "").endswith("start_session") or not prompt or "\nYour coordinator: " in prompt:
        return None
    recs = nested.load_records() if recs is None else recs
    me = nested._by_cli(recs, call.get("session_id"))
    zero = zero_station() if zero is None else zero
    if not me and not zero:
        return None
    return dict(ti, prompt=prompt + chain_lines(me, zero))
