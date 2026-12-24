"""The capture hook's front door (G15.18): a hook drops its event in the spool and is done; one worker files them.

On a long-run store (journal and index of hundreds of MB) filing one event costs seconds of CPU, far past the hook's
2 s limit: every call burned the processor, filed nothing and parked the event anyway. Here the hook only appends one
line; `fieldkit capture drain` (started at most every DRAIN_EVERY_S, below normal priority, one at a time) loads the
index once and files everything waiting. A small store is still filed by the hook itself. Nothing is dropped: a
claimed spool file is removed only after every row of it was handled, and a worker that died is taken up again."""
import contextlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import hookguard, store as st, switch

SYNC_BYTES = 2_000_000      # above this (journal + index) filing inside the hook is too dear
DRAIN_EVERY_S = 600
CHUNK = 500                 # rows filed per hold of the journal lock: other writers get a turn in between
SERVING = "FIELDKIT_HOOKD_SERVING"      # set inside the resident server: it never files (one slow call blocks the guard)

def must_defer(env=None):
    env = os.environ if env is None else env
    if env.get(SERVING):
        return True
    try:
        limit = int(env.get("FIELDKIT_CAPTURE_SYNC_BYTES") or SYNC_BYTES)
    except ValueError:
        limit = SYNC_BYTES
    size = 0
    for name in ("journal.jsonl", "index.json"):
        with contextlib.suppress(OSError):
            size += os.stat(st.capture_dir() / name).st_size
    return size > limit

def defer(agent, text, observed):
    """Append one event to the spool. O(one event): no journal, no index."""
    d = st.capture_dir()
    d.mkdir(parents=True, exist_ok=True)
    row = json.dumps({"agent": agent, "text": text, "observed": observed.isoformat()}, ensure_ascii=False) + "\n"
    with st._locked(d / "spool.lock"):
        with open(hookguard.spool_path(), "ab") as f:
            f.write(row.encode("utf-8", "surrogatepass"))
    maybe_drain()

def maybe_drain(popen=None, now=None):
    """Start the worker when none was started for DRAIN_EVERY_S (one stat on the common path). -> started?"""
    if os.environ.get("FIELDKIT_CAPTURE_NODRAIN"):
        return False
    stamp = st.capture_dir() / "drain.stamp"
    with contextlib.suppress(OSError):
        if (now or time.time()) - os.stat(stamp).st_mtime < DRAIN_EVERY_S:
            return False
    stamp.touch()
    os.utime(stamp)
    import subprocess

    from .. import proc as fkproc
    from ..core import nowindow
    env = {k: v for k, v in os.environ.items() if k != SERVING}
    flags = {"creationflags": 0x08000000 | 0x00004000} if os.name == "nt" else {"start_new_session": True}
    (popen or fkproc.Popen)([nowindow.windowless(sys.executable), "-m", "fieldkit", "capture", "drain"],
                            cwd=str(Path(__file__).resolve().parents[2]), env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
    return True

@contextlib.contextmanager
def _only_one(path):
    """-> True for the one holder. The operating system drops the lock when the holder dies: never a stale lock."""
    f = open(path, "a+b")
    try:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True
    finally:
        f.close()

def _offsets(path, value=None):
    if value is None:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    path.write_text(json.dumps(value), encoding="utf-8")
    return value

def drain_all(store=None, scope=None, chunk=CHUNK, lock=None, limit=None):
    """File every waiting event. -> {"handled", "bad", "busy"}. lock: contextlib.nullcontext for a caller that holds
    the lesson lock already. limit: rows this call may take, for a hook; the rest waits in the claim at its offset."""
    from . import hook, lesson
    d = st.capture_dir()
    d.mkdir(parents=True, exist_ok=True)
    out = {"handled": 0, "bad": 0, "busy": False}
    with _only_one(d / "drain.lock") as mine:
        if not mine:
            out["busy"] = True
            return out
        spool = hookguard.spool_path()
        with st._locked(d / "spool.lock"):
            if spool.is_file():
                os.replace(spool, spool.with_name(f"{spool.name}.{time.time_ns()}"))
        claims = sorted(spool.parent.glob(spool.name + ".*"))
        if not claims:
            return out
        store = store or st.Store()
        scope = scope or switch.read().get("scope")
        mark = d / "drain.offset"
        for claim in claims:
            with open(claim, "rb") as f:
                f.seek(_offsets(mark).get(claim.name, 0))
                while True:
                    take = chunk if limit is None else min(chunk, limit - out["handled"] - out["bad"])
                    if take <= 0:
                        return out
                    lines = [line for line in (f.readline() for _ in range(take)) if line]
                    if not lines:
                        break
                    with (lock or lesson.lock)(), store.batch():
                        for line in lines:
                            try:
                                row = json.loads(line.decode("utf-8", "replace"))
                                hook.handle(row["agent"], row["text"], store=store, scope=scope,
                                            observed=datetime.fromisoformat(row["observed"]), recover=False)
                                out["handled"] += 1
                            except (ValueError, KeyError, TypeError):
                                out["bad"] += 1
                                with open(d / "spool.bad", "ab") as b:      # a torn row is kept, never dropped
                                    b.write(line if line.endswith(b"\n") else line + b"\n")
                                bad_count(d, 1)
                    _offsets(mark, {claim.name: f.tell()})
            os.remove(claim)
            mark.unlink(missing_ok=True)
        if limit is None:                                  # too dear for a hook
            store.recover()
    return out

def bad_count(d, add=0):
    """How many torn spool rows are kept in spool.bad (one file, one count in spool.bad.count)."""
    p = d / "spool.bad.count"
    try:
        n = int(p.read_text().strip())
    except (OSError, ValueError):
        bad = d / "spool.bad"
        n = sum(1 for _ in open(bad, "rb")) - add if bad.is_file() else 0
    if add:
        n += add
        p.write_text(str(n))
    return n

def hook(stdin=None, agent="claude"):
    """The capture hook as the resident server runs it: admit only. A stated lesson files synchronously, so it is
    refused here (the client then runs the hook itself, the way it always did)."""
    stdin = stdin or sys.stdin
    text = stdin.buffer.read().decode("utf-8", "replace")
    if not switch.is_on():
        return 0
    if switch.read().get("scope"):
        raise RuntimeError("a lesson is on: not for the server")
    defer(agent, text, datetime.now(timezone.utc))
    return 0


def run_drain():
    """`fieldkit capture drain`: the worker."""
    if os.name != "nt":
        with contextlib.suppress(OSError):
            os.nice(10)
    out = drain_all()
    from . import loop
    if not loop.release_left():
        switch.ensure_schedule()
    return out
