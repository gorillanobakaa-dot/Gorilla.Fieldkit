"""G17.25 (relapse plan 4.3): an identical refused call is told that nothing changed since the first refusal.

The router remembers each refused call (tool + input) for WINDOW seconds with its first reason and a small
fingerprint of the work (the git index and HEAD, the sitrep folders). The gate judges every call afresh. When it
refuses the same call again inside the window with the same fingerprint, the reason starts with these words. Until
2026-12-24 the remembered answer also refused a call the gate allowed by then (an override, a closed inbox item). Standard library only (the hook has a 100 ms budget); fails open.
FIELDKIT_REPEAT_REFUSED=off switches it off.
State: <FIELDKIT_ROTATE_DIR or state/rotate>/refused/<transcript stem>.json
"""
import hashlib
import json
import os
import time
from pathlib import Path

WINDOW = 600


def _dir():
    from ..core.settings import state_root
    root = os.environ.get("FIELDKIT_ROTATE_DIR") or (state_root(Path(__file__).resolve().parents[2]) / "state" / "rotate")
    return Path(root) / "refused"


def _mt(p):
    try:
        return os.stat(p).st_mtime_ns
    except OSError:
        return 0


def fingerprint(cwd):
    """-> a string that changes when a commit, an add, a checkout or a sitrep file happens under cwd."""
    c = Path(cwd or ".")
    parts = []
    git = c / ".git"
    if git.is_file():                                    # a worktree: .git holds "gitdir: PATH"
        try:
            git = Path(git.read_text(encoding="utf-8").split(":", 1)[1].strip())
        except (OSError, IndexError):
            pass
    for name in ("index", "HEAD"):
        parts.append(_mt(git / name))
    for d in ("state/sitreps", "state/sitrep", "state/reports"):
        parts.append(_mt(c / d))
    return ",".join(str(p) for p in parts)


def _mode_stamp(call):
    """The session-mode file and its running list: a refusal that came from the mode is stale once the owner sets it (L03)."""
    try:
        from ..lifecycle import sessionmode as sm
        sid = sm.session_id(call)
        return ",".join(str(_mt(sm._path(sid, s))) for s in (".json", ".running.json"))
    except Exception:  # noqa: BLE001
        return ""

def _fp(call):
    return fingerprint(call.get("cwd")) + "|" + _mode_stamp(call)

def _key(call):
    s = json.dumps([call.get("tool_name") or "", call.get("tool_input") or {}], sort_keys=True, default=str)
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def _file(call):
    tp = call.get("transcript_path")
    return _dir() / (Path(tp).stem + ".json") if tp else None


def _load(f):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def repeat_reason(call, now=None):
    """-> the first reason when this exact call was refused within WINDOW and nothing changed since, else None."""
    try:
        if os.environ.get("FIELDKIT_REPEAT_REFUSED") == "off":
            return None
        f = _file(call)
        if not f:
            return None
        e = _load(f).get(_key(call))
        if not e or (now or time.time()) - e.get("t", 0) > WINDOW:
            return None
        if e.get("fp") != _fp(call):
            return None
        return ("REPEAT OF A REFUSED CALL (plan G17.25): this exact call was refused a moment ago and nothing has "
                "changed since (no report shown, no commit made). Change something first.\n")
    except Exception:  # noqa: BLE001 - fail open
        return None


def remember(call, reason, now=None):
    """Record a refused call with its first reason (an older entry for the same call keeps its reason)."""
    try:
        f = _file(call)
        if not f or not reason:
            return
        t = now or time.time()
        st = {k: v for k, v in _load(f).items() if t - v.get("t", 0) <= WINDOW}
        k = _key(call)
        old = st.get(k)
        st[k] = {"t": t, "fp": _fp(call), "reason": (old or {}).get("reason") or reason}
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(st), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
