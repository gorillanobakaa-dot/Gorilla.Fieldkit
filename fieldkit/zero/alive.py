"""Proof of death for a station of the agent net (owner, 2026-12-11, I-60): idle is not dead.

A lease renews only on a session's own hook events, so a session that waits between turns lapses while it is alive.
On 2026-12-11 that was read as death and the seat moved to a cold session. The seat now moves only on proof:

    the process recorded at check-in is gone from this computer (or its number was reused), or
    no process was recorded and the computer was restarted after the station's last check-in, or
    the agent's app reports the session archived.

Anything else (another computer, no process recorded and no restart, no psutil) is "unknown", and unknown is never death.
Windows and Linux; the agents are data (hosts.yaml).
"""
import contextlib
import json
import os
from pathlib import Path

from ..core import contain
from fieldkit.core.settings import load_yaml

START_SLACK_S = 120                      # a registry record is written within this long after its process starts


def adapters():
    return load_yaml((Path(__file__).with_name("hosts.yaml")).read_text(encoding="utf-8")) or {}


def is_host(name, cmdline, spec):
    """Pure: is a process of this name and command line the agent described by `spec`?"""
    stem = str(name or "").lower()
    stem = stem[:-4] if stem.endswith(".exe") else stem
    if stem in spec.get("names", []):
        return True
    if stem not in spec.get("runtimes", []):
        return False
    args = " ".join(str(a) for a in (cmdline or [])[1:]).replace("\\", "/").lower()
    return any(m.lower() in args for m in spec.get("markers", []))


def host_process(kind, parents=None):
    """-> {"pid", "pid_start"} of the agent process this call runs under, or {}. Never raises."""
    try:
        spec = adapters().get(kind)
        if not spec or not contain.psutil:
            return {}
        for p in parents if parents is not None else contain.psutil.Process(os.getpid()).parents():
            try:
                name = p.name()
                try:
                    cmd = p.cmdline()
                except (contain.psutil.Error, OSError):
                    cmd = []
                if is_host(name, cmd, spec):
                    return {"pid": p.pid, "pid_start": round(p.create_time(), 3)}
            except (contain.psutil.Error, OSError):
                continue
    except Exception:  # noqa: BLE001 - no process recorded is "unknown", never a failed check-in
        pass
    return {}


def running(pid, start):
    """True when PID is alive and is the process that was recorded (a reused number is not)."""
    ct = contain.ctime(pid)
    return ct is not None and (not start or abs(ct - float(start)) <= contain.CT_TOL)


def restarted_since(when):
    """True when this computer started after `when` (epoch seconds): every process from before that start is gone, so
    it is proof of death that needs no recorded process. False when the start time cannot be read."""
    try:
        return bool(when) and contain.psutil.boot_time() > float(when) + START_SLACK_S
    except Exception:  # noqa: BLE001 - an unreadable start time proves nothing
        return False


_READ = {}         # inside one snapshot(): (kind, home) -> the agent's own process records, read once for the batch


def _records(kind, home):
    """The process records an agent keeps of its sessions. In a batch each file is read once, not once per station:
    1,462 proofs read the same files 1,462 times and took 21 s (2026-12-24)."""
    key = (kind, str(home or ""))
    if key in _READ:
        return _READ[key]
    pattern, out = (adapters().get(kind) or {}).get("registry"), []
    for f in Path(home or Path.home()).glob(pattern) if pattern else ():
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    if _SNAPSHOT:
        _READ[key] = out
    return out


def registered(kind, session, home=None):
    """-> the PID of a live process the agent's own records name for this session, or None."""
    if not session:
        return None
    for d in _records(kind, home):
        try:
            if d.get("sessionId") != session:
                continue
            pid, begun = int(d["pid"]), float(d.get("startedAt") or 0) / 1000
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        ct = contain.ctime(pid)
        if ct is not None and (not begun or ct <= begun + START_SLACK_S):
            return pid
    return None


_SNAPSHOT = []     # archived session ids read once for a batch of proofs (snapshot()); empty = read every call


@contextlib.contextmanager
def snapshot():
    """Read the app's session store ONCE for a batch of proofs. Without it, retiring 726 notes re-read every session
    file per note (150,000 reads, 78 s inside one PreToolUse hook, 2026-12-14: hooks timed out and actions ran
    unchecked). One batch is one point in time, so a single read is exact for it."""
    try:
        from ..lifecycle import desktop
        ids = frozenset(s["cli"] for s in desktop.sessions() if s["archived"] and s["cli"])
    except Exception:  # noqa: BLE001 - an unreadable app store proves nothing: fall back to per-call reads
        ids = None
    _SNAPSHOT.append(ids)
    try:
        yield
    finally:
        _SNAPSHOT.pop()
        if not _SNAPSHOT:
            _READ.clear()


def archived(kind, session):
    """True when the agent's app says this session is archived. Never raises."""
    if kind != "claude" or not session:
        return False
    if _SNAPSHOT and _SNAPSHOT[-1] is not None:
        return session in _SNAPSHOT[-1]
    try:
        from ..lifecycle import desktop
        return any(s["cli"] == session and s["archived"] for s in desktop.sessions())
    except Exception:  # noqa: BLE001 - an unreadable app store proves nothing
        return False


def proof(station, rec, here):
    """-> (dead, why): True = proven dead, False = proven alive, None = unknown (never treated as dead).
    `here` is this computer's name."""
    rec = rec or {}
    kind, session = station.split(":", 1)[0], rec.get("session")
    if station.rsplit("@", 1)[-1] != here:
        return None, "it is on another computer: its process cannot be read from here"
    if archived(kind, session):
        return True, "its app reports the session archived"
    if not contain.psutil:
        return None, "psutil is missing: no process can be read"
    pid = registered(kind, session)
    if pid:
        return False, f"its process {pid} is running"
    if not rec.get("pid"):
        if restarted_since(rec.get("last")):          # 515 old stations held 16,292 notes open for ever (2026-12-23)
            return True, "the computer was restarted after its last check-in: its process is gone"
        return None, "no process was recorded at its check-in"
    if running(rec["pid"], rec.get("pid_start")):
        return False, f"its process {rec['pid']} is running"
    return True, f"its process {rec['pid']} is gone"
