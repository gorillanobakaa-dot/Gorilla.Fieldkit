"""A heavy job asks the fan for Compile mode first, and slows the CPU second (owner, 2026-12-12: "they could not be
bothered to set TPFanControl to Compile mode ... Compile mode is far more aggressive and cools better").

    job(label, say)      a context manager around a guarded heavy job. On entry, when Gorilla TPFanControl runs with a
                         healthy status (fresh file, fault=0, sample_ok=1) and is not already in Compile (5) or
                         Gorilla (4), the mode is switched to Compile and the previous one written down; on exit the
                         LAST job out puts the previous mode back. Both switches are logged through `say`.
    compile_on()         True while the status file says Compile and is healthy (the governor reads it).

The interface is the engine's own: the shared section "Global\\TPFanControl_State_v2" (the one the tray window uses):
cmdMode = the mode, cmdSmart = -1, cmdGorillaTarget/Floor = -1 (unchanged), then cmdSeq is bumped. Never a UI click.
The change is proven by the status file (mode=5 within WAIT_S), never by the write returning.

Rules: TPFanControl not running or faulty -> nothing changes and one plain line is said. It is never started here
(2026-11-15: it shut the L15 down twice). Manual (3) is never left: its fan level cannot be put back from here.
Several jobs (processes) share one switch: each job leaves a file with its pid under state/thermal/fanmode/jobs; the
marker `previous.json` holds the mode to restore; the last live job out restores it. A crash that leaves the marker
with no live job is restored by the next job to start or end. Windows only; elsewhere every call does nothing.
"""
import ctypes
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import buildguard

SHARED_NAME = "Global\\TPFanControl_State_v2"
WAIT_S = 20.0                      # the engine writes status.txt every 5 s and takes the command at its next cycle
COMPILE, GORILLA = 5, 4
KEEP_MODES = (4, 5)                # already cooling: nothing to switch


class _Shared(ctypes.Structure):
    """The head of FCSHARED (fancontrol/sharedstate.h) up to cmdGorillaFloor: the engine's own layout."""
    _fields_ = [("stateSeq", ctypes.c_long), ("cmdSeq", ctypes.c_long), ("ackSeq", ctypes.c_long),
                ("mode", ctypes.c_int), ("smartLevel", ctypes.c_int), ("fanCtrl", ctypes.c_int),
                ("fan1lo", ctypes.c_int), ("fan1hi", ctypes.c_int), ("fan2lo", ctypes.c_int), ("fan2hi", ctypes.c_int),
                ("sensors", ctypes.c_int * 12),
                ("cmdMode", ctypes.c_int), ("cmdSmart", ctypes.c_int), ("cmdLevelText", ctypes.c_char * 16),
                ("gorillaTarget", ctypes.c_int), ("gorillaFloor", ctypes.c_int),
                ("cmdGorillaTarget", ctypes.c_int), ("cmdGorillaFloor", ctypes.c_int)]


def _dir(folder=None):
    from ..core import settings
    return Path(folder) if folder else settings.state_root() / "state" / "thermal" / "fanmode"


def healthy(path=None, now=None):
    """-> (status dict, why-not). The fan control runs and reports well: fresh file, fault=0, sample_ok=1."""
    path = Path(path or buildguard.STATUS)
    try:
        age = (now or time.time()) - path.stat().st_mtime
    except OSError:
        return None, "Gorilla TPFanControl is not running (no status file)"
    if age > buildguard.FRESH_S:
        return None, f"Gorilla TPFanControl is not running (its status has not changed for {age:.0f} s)"
    s = buildguard.read_status(path) or {}
    if s.get("fault", 0) != 0 or s.get("sample_ok", 1) != 1:
        return None, f"Gorilla TPFanControl reports a fault ({s.get('fault_reason', 'sample not ok')})"
    if s.get("mode") not in buildguard.MODE_NAMES:
        return None, "Gorilla TPFanControl's status has no known mode"
    return s, None


def compile_on(path=None, now=None):
    s, _ = healthy(path, now)
    return bool(s) and s.get("mode") == COMPILE


def request_mode(mode, name=SHARED_NAME):
    """Ask the engine for a mode through its shared section. -> True when the command was written."""
    if sys.platform != "win32":
        return False
    k32 = ctypes.windll.kernel32
    k32.OpenFileMappingA.restype = ctypes.c_void_p
    k32.MapViewOfFile.restype = ctypes.c_void_p
    k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_size_t]
    k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.OpenFileMappingA(0xF001F, False, name.encode("ascii"))     # FILE_MAP_ALL_ACCESS
    if not h:
        return False
    try:
        view = k32.MapViewOfFile(h, 0xF001F, 0, 0, ctypes.sizeof(_Shared))
        if not view:
            return False
        try:
            sh = _Shared.from_address(view)
            sh.cmdSmart = -1
            sh.cmdGorillaTarget = -1
            sh.cmdGorillaFloor = -1
            sh.cmdMode = int(mode)
            sh.cmdSeq = (sh.cmdSeq + 1) & 0x7FFFFFFF
            return True
        finally:
            k32.UnmapViewOfFile(view)
    finally:
        k32.CloseHandle(h)


def _alive(pid):
    from ..peers.peers import pid_alive
    return pid_alive(int(pid))


def _jobs(d, pid=None, alive=_alive):
    """The live job files (dead ones are removed), other than `pid`."""
    out = []
    for f in sorted((d / "jobs").glob("*.json")) if (d / "jobs").is_dir() else []:
        try:
            p = int(f.stem)
        except ValueError:
            continue
        if p != pid and not alive(p):
            f.unlink(missing_ok=True)
        elif p != pid:
            out.append(p)
    return out


def _confirm(want, path, say, wait_s, sleep, now):
    t0 = now()
    while now() - t0 <= wait_s:
        s, _ = healthy(path)
        if s and s.get("mode") == want:
            return True
        sleep(1.0)
    return False


@contextmanager
def job(label="job", say=print, folder=None, status=None, request=None, alive=_alive, pid=None, wait_s=WAIT_S,
        sleep=time.sleep, now=time.time, platform=None):
    """Compile mode for as long as a heavy job runs. Never raises for the fan: a fan that cannot be switched says one
    plain line and the job goes on (the governor still holds the temperature)."""
    platform = platform or sys.platform
    if platform != "win32":
        yield
        return
    request = request or request_mode
    d = _dir(folder)
    pid = pid or os.getpid()
    mine = False
    try:
        s, why = healthy(status)
        if s is None:
            say(f"  fan mode: unchanged: {why}; not started here")
        else:
            (d / "jobs").mkdir(parents=True, exist_ok=True)
            _jobs(d, pid, alive)                              # drop jobs of dead processes
            (d / "jobs" / f"{pid}.json").write_text(json.dumps({"pid": pid, "label": label, "t": time.time()}),
                                                    encoding="utf-8")
            mine = True
            mode = s.get("mode")
            marker = d / "previous.json"
            if mode in KEEP_MODES:
                say(f"  fan mode: already {buildguard.MODE_NAMES[mode]}; nothing to switch")
            elif mode == 3:
                say("  fan mode: unchanged: Manual mode (its fan level cannot be put back from here)")
            else:
                if not marker.exists():
                    marker.write_text(json.dumps({"previous": mode, "by": pid, "label": label}), encoding="utf-8")
                if request(COMPILE) and _confirm(COMPILE, status, say, wait_s, sleep, now):
                    say(f"  fan mode: {buildguard.MODE_NAMES.get(mode, mode)} -> Compile for the job (put back when "
                        "the last heavy job ends)")
                else:
                    marker.unlink(missing_ok=True)
                    say("  fan mode: unchanged: the fan control did not take the Compile request in "
                        f"{wait_s:.0f} s")
    except Exception as e:  # noqa: BLE001 - the fan is never a reason to fail a job
        say(f"  fan mode: unchanged: {e}")
    try:
        yield
    finally:
        if mine:
            try:
                (d / "jobs" / f"{pid}.json").unlink(missing_ok=True)
                restore(d, say, status, request, alive, wait_s, sleep, now)
            except Exception as e:  # noqa: BLE001
                say(f"  fan mode: not put back: {e}")


def restore(d, say=print, status=None, request=None, alive=_alive, wait_s=WAIT_S, sleep=time.sleep, now=time.time):
    """The last live job out puts the previous mode back. -> the mode restored, or None."""
    d = Path(d)
    marker = d / "previous.json"
    if not marker.exists() or _jobs(d, None, alive):
        return None
    try:
        prev = int(json.loads(marker.read_text(encoding="utf-8"))["previous"])
    except (OSError, ValueError, KeyError):
        marker.unlink(missing_ok=True)
        return None
    marker.unlink(missing_ok=True)
    s, why = healthy(status)
    if s is None:
        say(f"  fan mode: not put back to {buildguard.MODE_NAMES.get(prev, prev)}: {why}")
        return None
    if s.get("mode") != COMPILE:
        say(f"  fan mode: left as it is ({buildguard.MODE_NAMES.get(s.get('mode'), s.get('mode'))}): "
            "somebody changed it during the job")
        return None
    request = request or request_mode
    if request(prev) and _confirm(prev, status, say, wait_s, sleep, now):
        say(f"  fan mode: Compile -> {buildguard.MODE_NAMES.get(prev, prev)} (the last heavy job ended)")
        return prev
    say(f"  fan mode: could not put back {buildguard.MODE_NAMES.get(prev, prev)} in {wait_s:.0f} s; it stays Compile")
    return None
