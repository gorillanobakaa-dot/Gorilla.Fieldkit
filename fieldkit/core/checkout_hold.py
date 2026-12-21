"""A running build holds the checkouts it reads; nothing fast-forwards a held checkout (P29, owner order 2026-11-16).

Firefox 160's install was aborted twice ("the checkout moved during the run") after build and package were green:
the peers-link listener's self_update fast-forwarded ~/Documents/Scripts/Fieldkit main under the emerge run. The
runner already detects a move (emerge/runner.moved); this stops the move at its source.

  hold(label, checkouts) -> a lock file under state/checkout-holds/ naming the PID and the checkouts;
  release(path)          -> the lock is gone (the runner's finally);
  busy(checkout)         -> why the checkout is held, or None. A lock whose PID is dead is stale and ignored.

Every code path that fast-forwards a checkout asks busy() first and leaves the checkout alone when held:
peers/link.self_update, core/sync.apply (sync --apply) and method/train.unfreeze (ship unfreeze).
Pure file reads plus one PID check; no git call.
"""
import json
import os
import time
from pathlib import Path


def _dir(root=None):
    from .settings import state_root
    return Path(state_root(root)) / "state" / "checkout-holds"


def _norm(p):
    try:
        return os.path.normcase(str(Path(p).resolve()))
    except OSError:
        return os.path.normcase(str(p))


def _born(pid):
    """-> when the process with this PID started (epoch seconds), or None. A PID is reused: the pair says who it was."""
    try:
        import psutil
        return psutil.Process(int(pid)).create_time()
    except Exception:  # noqa: BLE001  gone, a bad PID, or no psutil
        return None


def _since(text):
    """-> the lock's `since` (local time, as hold() writes it) in epoch seconds, or None."""
    try:
        return time.mktime(time.strptime(str(text), "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return None


def _alive(pid, born=None, since=None):
    """Alive, and (when the lock recorded it) the same process: Windows hands a dead PID to the next new process, which
    made a stale lock look live (PR 1268, 2026-12-13). A lock written before `born` was recorded still has `since`:
    a process that started after the lock was written cannot be the one that wrote it (2026-12-21: a lock of
    2026-12-08 held the main checkout 233 commits behind main because PID 18532 had become a conhost.exe of 12-20)."""
    try:
        import psutil
        p = psutil.Process(int(pid))
        if not (p.is_running() and p.status() != psutil.STATUS_ZOMBIE):
            return False
        if born is None:
            written = _since(since)
            return written is None or p.create_time() <= written + 2
        return abs(p.create_time() - float(born)) < 2
    except Exception:  # noqa: BLE001  gone, a bad PID, or no psutil
        return False


def hold(label, checkouts, root=None, pid=None, born=None):
    """Write the lock; -> its path. Never raises: a build is never failed by its own lock (it still detects a move)."""
    d = _dir(root)
    pid = pid or os.getpid()
    p = d / f"{pid}-{int(time.time() * 1000)}.json"
    try:
        d.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"pid": pid, "born": born if born is not None else _born(pid), "label": label, "since": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                 "checkouts": [str(c) for c in checkouts]}, indent=1), encoding="utf-8")
    except OSError:
        return None
    return p


def release(path):
    if path:
        try:
            Path(path).unlink()
        except OSError:
            pass


def holds(root=None):
    """-> the live locks (a dead PID's lock is skipped)."""
    out = []
    for f in sorted(_dir(root).glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if _alive(rec.get("pid"), rec.get("born"), rec.get("since")):
            out.append(dict(rec, file=str(f)))
    return out


def busy(checkout, root=None):
    """-> a sentence naming the run that holds `checkout`, or None when nothing live holds it."""
    me = _norm(checkout)
    for rec in holds(root):
        if any(_norm(c) == me for c in rec.get("checkouts", [])):
            return f"held by {rec.get('label', '?')} (PID {rec['pid']}, since {rec.get('since', '?')})"
    return None
