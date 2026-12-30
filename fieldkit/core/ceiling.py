"""A hard ceiling on what Fieldkit's background work takes from the processor, on any computer.

    hold_for(args)     hold() when this command is background work: `--scheduled`, or named under `held` in lowprio.yaml
    hold_loop()        the same for a loop that counts its cost (hog/registry.count_children calls it)
    hold()             this process and every program it starts use at most SHARE of the whole processor
    on()               True once this process is held

The slow clock (lowprio.quietly) only helps a new processor. A 2010 laptop has two slow cores and no such clock: there one
check kept a whole core busy for a minute and one keeper round for 34 to 86 seconds, and its BIOS starts the fan too late
(owner 2026-12-30, docs/VISION.md). So the amount is limited, not the speed.
Windows: one named job object; all held work of this person shares ONE ceiling and the system itself enforces it. Linux and
macOS: each held process looks once a second and pauses until its own use and that of its ended children is back at the share. Work takes longer, nothing is ended or left out.
Off: FIELDKIT_LOWPRIO=0 (a person who waits), and on GitHub's computers (CI)."""
import os
import sys
import time

SHARE = 0.20            # of all cores together. not measured on a 2010 laptop: on two cores it is less than half of one core
JOB = "Local\\Fieldkit-background"
LOOK_S = 1.0            # not measured: a second is short enough for a small fan and costs one clock read
_held = {"on": False, "job": None}


def on():
    return _held["on"]


def wanted(args):
    from .lowprio import _lists
    words = [a for a in args if not a.startswith("-")]
    return "--scheduled" in args or any(words[:len(h.split())] == h.split() for h in _lists().get("held") or ())


def allowed():
    """False for a person who waits, on GitHub's computers, and inside a test run (it would hold every test after it)."""
    return os.environ.get("FIELDKIT_LOWPRIO") != "0" and not os.environ.get("CI") and "pytest" not in sys.modules


def hold_for(args):
    return bool(wanted(args) and allowed() and hold())


def hold_loop():
    return bool(allowed() and hold())


def hold(share=SHARE, name=JOB):
    """-> True when this process is held now. Never raises: work without a ceiling is better than no work."""
    if not _held["on"]:
        try:
            _held["on"] = _join(share, name) if sys.platform == "win32" else _pace(share)
        except (OSError, AttributeError, ValueError, ImportError):
            return False
    return _held["on"]


def _join(share, name):
    import ctypes
    from ctypes import wintypes as w

    from .lowprio import BREAKAWAY_OK, _limit_structs
    k = ctypes.windll.kernel32
    k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = w.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    job = k.CreateJobObjectW(None, name)               # the same name opens the same group: all held work shares ONE ceiling
    info = _limit_structs()[1]()
    info.Basic.LimitFlags = BREAKAWAY_OK               # a window or a job that must outlive us may leave (fieldkit.proc)
    rate = (w.DWORD * 2)(0x1 | 0x4, int(share * 10000))        # on, and a hard ceiling; in hundredths of a percent
    k.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)]
    inside = w.BOOL(0)                                 # started by held work: it is in the group already
    if job and k.IsProcessInJob(k.GetCurrentProcess(), job, ctypes.byref(inside)) and inside.value:
        _held["job"] = job
        return True
    ok = bool(job and k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
              and k.SetInformationJobObject(job, 15, ctypes.byref(rate), ctypes.sizeof(rate))
              and k.AssignProcessToJobObject(job, k.GetCurrentProcess()))
    _held["job"] = job if ok else None
    return ok


def _used():
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system


class Pace:
    """What a held process owes: the time its use since the last look needs at the share, less the time that passed."""

    def __init__(self, share, cores=None, used=_used, clock=time.monotonic, sleep=time.sleep):
        self.rate = share * (cores or os.cpu_count() or 1)
        self.used, self.clock, self.sleep = used, clock, sleep
        self.was = (used(), clock())

    def look(self, *_signal):
        spent, passed = self.used() - self.was[0], self.clock() - self.was[1]
        owed = spent / self.rate - passed
        if owed > 0:
            self.sleep(owed)
        self.was = (self.used(), self.clock())


def _pace(share):
    import signal
    signal.signal(signal.SIGALRM, Pace(share).look)            # a child starts with neither: it is counted when it ended
    signal.setitimer(signal.ITIMER_REAL, LOOK_S, LOOK_S)
    return True
