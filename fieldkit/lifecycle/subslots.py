"""Sub-agents RUNNING at once, and what the Economy searches of a job may cost (owner, 2026-12-03 and 2026-12-06).

    Economy 1 (a second slot only when the owner says so), Time-Sensitive 2, Fast 4; Economy searches of one job: 1 USD.

Claude Code keeps every child beside its parent: <session>/subagents/agent-ID.jsonl and agent-ID.meta.json. A live probe
(2026-12-06, one Explore on Haiku) showed the meta file carries `toolUseId` from the start and `finished: true` at the
end, so a finished child frees its place with no extra hook. A start is reserved before the child's files exist, under a
lock, so two starts in one message cannot both take the last place.

The money limit is checked before a start: it refuses the next search, it cannot stop one that is already running.
A session of another product has no such files: `known()` is False and sessionmode.py keeps counting starts there.
Stdlib only until a price is needed: this runs inside the PreToolUse hook, on Agent calls.
"""
import contextlib
import json
import os
import time
from pathlib import Path

RUNNING = {"economy": 1, "time-sensitive": 2, "fast": 4}
JOB_USD = 1.0
#: held back for the search being started and for each one still running
RESERVE_USD = 0.10
#: a reservation whose child never appeared (the call was refused later or failed) is dropped after this
PENDING_S = 120
#: a child with no end mark and no new line for this long is dead (a tool call ends after 10 minutes)
DEAD_S = 1800
LOCK_WAIT_S, LOCK_STALE_S = 3, 30


def known(call):
    """True when this call's session keeps its children where they can be read (a Claude Code transcript)."""
    tp = str((call or {}).get("transcript_path") or "")
    return bool((call or {}).get("tool_use_id")) and tp.endswith(".jsonl") and Path(tp).is_file()


def _ended(jsonl):
    """Does the child's transcript end with a finished answer? (a version that writes no `finished` mark)"""
    with open(jsonl, "rb") as f:
        f.seek(max(0, jsonl.stat().st_size - 262_144))
        lines = f.read().splitlines()
    for raw in reversed(lines):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        return d.get("type") == "assistant" and (d.get("message") or {}).get("stop_reason") in ("end_turn", "stop_sequence")
    return False


def _returned(transcript, use):
    """Did the parent get this child's answer? The proof a silent child is over (G14.47): a tool_result line naming its
    tool use id. Read line by line, only for a child that is silent and unmarked; never raises (unread: not returned)."""
    if not use:
        return False
    needle = str(use).encode()
    try:
        with open(transcript, "rb") as f:
            for line in f:
                if needle in line and b"tool_result" in line:
                    return True
    except OSError:
        pass
    return False


def children(transcript, now=None):
    """-> [{"use": tool use id, "running": bool}] of every child of the session."""
    now = time.time() if now is None else now
    out = []
    for meta in sorted((Path(transcript).with_suffix("") / "subagents").glob("agent-*.meta.json")):
        jsonl = meta.with_name(meta.name[:-len(".meta.json")] + ".jsonl")
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}                                       # being written: it counts as running while it is fresh
        try:
            last = max(f.stat().st_mtime for f in (meta, jsonl) if f.exists())
            done = bool(d.get("finished")) or (jsonl.exists() and _ended(jsonl))
        except (OSError, ValueError):
            last, done = now, False
        use = d.get("toolUseId")
        # silent for DEAD_S is a slow child, not a dead one: it is over only when its parent has its answer
        out.append({"use": use, "running": not done and (now - last < DEAD_S or not _returned(transcript, use))})
    return out


def spent(transcript):
    """-> USD of all children of the session. Raises when a call has no price: an unknown bill is not a small one."""
    from ..tokens import session_cost as sc

    folder = Path(transcript).with_suffix("") / "subagents"
    side = folder / "spent-cache.json"                    # {file name: [size, mtime_ns, usd]}: a finished child is priced once
    try:
        saved = json.loads(side.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    fresh, total = {}, 0.0
    for f in sorted(folder.glob("*.jsonl")):
        try:
            st = f.stat()
        except OSError:
            continue
        key = [st.st_size, st.st_mtime_ns]
        hit = saved.get(f.name)
        if isinstance(hit, list) and hit[:2] == key:
            usd = float(hit[2])
        else:
            class One(sc.ClaudeCode):
                def files(self, path, _f=f):
                    return [_f]
            usd = 0.0
            for c in One().read(Path(transcript), {}):
                sc.price_call(c, sc.prices())
                if not c["priced"]:
                    raise ValueError("a sub-agent call has no price")
                usd += c["usd"]
        fresh[f.name] = key + [usd]
        total += usd
    if fresh != saved:
        with contextlib.suppress(OSError):
            side.write_text(json.dumps(fresh), encoding="utf-8")
    return total


@contextlib.contextmanager
def _lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    end = time.time() + LOCK_WAIT_S
    while True:
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except OSError:
            with contextlib.suppress(OSError):
                from .jobpid import lock_left                  # only a second caller at the same moment comes here
                if lock_left(path, LOCK_STALE_S):              # its process is gone; a slow one keeps its lock
                    path.unlink()
                    continue
            if time.time() > end:
                raise TimeoutError("the sub-agent slots are locked by another call") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            path.unlink()


def release(call, state):
    """Give back the place `admit` reserved for this call (a later gate refused it): L02, the place stayed 120 s."""
    try:
        with _lock(state.with_suffix(".lock")):
            held = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
            if held.pop(call["tool_use_id"], None) is not None:
                state.write_text(json.dumps(held), encoding="utf-8")
    except Exception:  # noqa: BLE001 - a place that stays is dropped by PENDING_S
        pass


def admit(call, rec, state, now=None):
    """-> None when the start is allowed (its place is then reserved in the file `state`), else why not. Any doubt refuses."""
    now = time.time() if now is None else now
    speed = rec.get("speed") if rec.get("speed") in RUNNING else "economy"
    cap = RUNNING[speed] + (1 if speed == "economy" and rec.get("second_search") else 0)
    try:
        with _lock(state.with_suffix(".lock")):
            kids = children(call["transcript_path"], now)
            seen = {k["use"] for k in kids}
            held = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
            held = {u: t for u, t in held.items() if u not in seen and now - t < PENDING_S and u != call["tool_use_id"]}
            running = sum(k["running"] for k in kids) + len(held)
            if running >= cap:
                return f"{running} sub-agent(s) running, at most {cap} at once; wait for one to finish"
            if speed == "economy":
                usd = float(rec.get("search_spent") or 0) + spent(call["transcript_path"])
                if usd + RESERVE_USD * (running + 1) > JOB_USD:
                    return f"the searches of this job cost ${usd:.2f} of ${JOB_USD:.2f}; no further one starts"
            held[call["tool_use_id"]] = now
            state.write_text(json.dumps(held), encoding="utf-8")
            return None
    except Exception as e:  # noqa: BLE001 - slots or bill unreadable: fail closed
        return f"the running sub-agents or their cost could not be read ({type(e).__name__}: {str(e)[:80]})"
