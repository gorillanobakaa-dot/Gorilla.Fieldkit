"""Background Fieldkit work is polite: below-normal priority, dies with its window, pauses while the computer is hot
(heat emergency, owner 2026-12-11).

    lower()            this process runs at below-normal priority (Windows) / nice 10 (Linux). Never raises, never raises
                       a priority. FIELDKIT_LOWPRIO=0 turns it off for one command.
    lower_for(args)    lower() when the command line starts with one of the verbs in lowprio.yaml (data, not code);
                       foreman() when it starts with one of its foremen
    foreman()          Windows: this process runs at NORMAL processor, disk and memory priority. For the program that
                       hands out the work (the keeper): a timer starts it below its own workers. Never lowers one.
    kill_on_close()    Windows: this process joins a Job Object with KILL_ON_JOB_CLOSE, so every child dies with it
                       (closing the window, killing the parent). Programs that must outlive it are started with
                       CREATE_BREAKAWAY_FROM_JOB (fieldkit.proc does that for daemons). Linux: SIGHUP and SIGTERM end
                       the children first. Not set up when an outer job forbids breakaway: daemons would die with it.
    slow_clock(on)     Windows: this process runs on the processor's slow clock (what Task Manager calls efficiency mode).
                       A low priority alone changes no clock and no fan. A child does NOT inherit it.
    quietly()          `with quietly():` everything done inside, and every Fieldkit program started inside, runs quietly
    cool_point(label)  call inside a long scan loop: while a sensor reads too hot it says so once and waits
                       (Ctrl+C stops it); one clock read when nothing is wrong.
"""
import contextlib
import os
import sys
import time
from pathlib import Path

#: the word a quiet program hands to the programs it starts
QUIET = "FIELDKIT_QUIET"
CFG = Path(__file__).with_name("lowprio.yaml")
BELOW_NORMAL, NORMAL, IDLE = 0x00004000, 0x00000020, 0x00000040
KILL_ON_JOB_CLOSE, BREAKAWAY_OK, SILENT_BREAKAWAY_OK = 0x2000, 0x800, 0x1000
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_job = None
_active = False                    # our own job exists: daemons must break away from it


def active():
    return _active


def lower():
    """-> True when the priority was lowered."""
    if os.environ.get("FIELDKIT_LOWPRIO") == "0":
        return False
    try:
        if sys.platform == "win32":
            import ctypes
            k = ctypes.windll.kernel32
            k.GetCurrentProcess.restype = ctypes.c_void_p
            k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            h = k.GetCurrentProcess()
            k.GetPriorityClass.argtypes = [ctypes.c_void_p]
            current = k.GetPriorityClass(h)
            if current in (0x40, BELOW_NORMAL):               # idle or already below normal: leave it
                return current == BELOW_NORMAL
            return bool(k.SetPriorityClass(h, BELOW_NORMAL))
        current = os.nice(0)
        if current < 10:
            os.nice(10 - current)
        return True
    except (OSError, AttributeError, ValueError):
        return False


def slow_clock(on=True):
    """-> True when Windows took the word. A system without it answers False: the priority is all there is."""
    if sys.platform != "win32":
        return False           # Linux and macOS: the child's own low priority is all there is
    if os.environ.get("FIELDKIT_LOWPRIO") == "0":
        return False
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint]
        word = (ctypes.c_ulong * 3)(1, int(on), int(on))      # version 1, the execution speed: ours to set, slow; or not ours
        return bool(k.SetProcessInformation(k.GetCurrentProcess(), 4, word, ctypes.sizeof(word)))    # 4: power throttling
    except (OSError, AttributeError, ValueError):
        return False


def quiet_child():
    """A program started inside quietly() (fieldkit/__init__.py calls this when it reads the word QUIET)."""
    lower()
    return slow_clock()


@contextlib.contextmanager
def quietly():
    """The slow clock for this process and, by one word in the environment, for each Fieldkit program it starts and
    each one those start. This process gets its own clock back at the end; its priority is never touched, because
    Linux lets nobody raise it again. Measured 2026-12-30: one piece of work 0.42 s at full clock, the same at a low
    priority, 1.97 s on the slow clock."""
    had = os.environ.get(QUIET)
    os.environ[QUIET] = "1"
    slow_clock()
    try:
        yield
    finally:
        if had is None:                       # an outer quietly() still stands: leave its clock alone
            os.environ.pop(QUIET, None)
            slow_clock(False)


def foreman():
    """-> True when this process now runs at normal processor, disk and memory priority."""
    if sys.platform != "win32":
        return False           # a Linux or macOS timer says Nice=10: the processor only, the disk queue is left alone
    try:
        import ctypes
        k, nt, word = ctypes.windll.kernel32, ctypes.windll.ntdll, ctypes.c_ulong
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.GetPriorityClass.argtypes = [ctypes.c_void_p]
        k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k.SetProcessInformation.argtypes = nt.NtSetInformationProcess.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint]
        h = k.GetCurrentProcess()
        cpu = k.GetPriorityClass(h) not in (IDLE, BELOW_NORMAL) or bool(k.SetPriorityClass(h, NORMAL))
        disk = nt.NtSetInformationProcess(h, 33, ctypes.byref(word(2)), 4) == 0      # ProcessIoPriority: normal
        memory = bool(k.SetProcessInformation(h, 0, ctypes.byref(word(5)), 4))       # ProcessMemoryPriority: normal
        return cpu and disk and memory
    except (OSError, AttributeError, ValueError):
        return False


def _lists():
    """-> {name: [words]}. The file holds plain lists of words only, so it is read without the YAML reader: that one
    costs every program that stands all day 3 MB (G19.521)."""
    out, name = {}, ""
    for line in CFG.read_text(encoding="utf-8").splitlines():
        line = line.partition("#")[0].rstrip()
        if line.startswith("  - "):
            out[name].append(line[4:].strip())
        elif line:
            name = line.rstrip(":")
            out[name] = []
    return out


def verbs():
    return tuple(_lists().get("verbs") or ())


def lower_for(args):
    """The priority a command runs at (lowprio.yaml): lowered for the commands that run in the background or scan a
    lot, normal for a foreman. -> True when it was lowered."""
    if not args:
        return False
    first = next((a for a in args if not a.startswith("-")), "")
    lists = _lists()
    if first in (lists.get("foreman") or ()):
        foreman()
        return False
    if first in (lists.get("verbs") or ()):
        return lower()
    return False


def _limit_structs():
    import ctypes
    from ctypes import wintypes as w

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("a", "b", "c", "d", "e", "f")]

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]
    return Basic, Extended


def _outer_allows_breakaway():
    """True when this process is in no job, or in one that lets a child break away."""
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = w.HANDLE
    k.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, ctypes.POINTER(w.BOOL)]
    inside = w.BOOL(0)
    if not k.IsProcessInJob(k.GetCurrentProcess(), None, ctypes.byref(inside)) or not inside.value:
        return True
    Basic, _ = _limit_structs()
    info = Basic()
    k.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    if not k.QueryInformationJobObject(None, 2, ctypes.byref(info), ctypes.sizeof(info), None):
        return False
    return bool(info.LimitFlags & (BREAKAWAY_OK | SILENT_BREAKAWAY_OK))


def kill_on_close():
    """-> True when the children now die with this process."""
    global _job, _active
    if _job is not None or os.environ.get("FIELDKIT_KILL_ON_CLOSE") == "0":
        return _job is not None or _active
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes as w
            if not _outer_allows_breakaway():
                return False
            k = ctypes.windll.kernel32
            k.CreateJobObjectW.restype = w.HANDLE
            k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
            k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
            k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
            k.GetCurrentProcess.restype = w.HANDLE
            _, Extended = _limit_structs()
            job = k.CreateJobObjectW(None, None)
            if not job:
                return False
            info = Extended()
            info.Basic.LimitFlags = KILL_ON_JOB_CLOSE | BREAKAWAY_OK
            if not k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
                return False
            if not k.AssignProcessToJobObject(job, k.GetCurrentProcess()):
                return False
            _job, _active = job, True
            return True
        import signal

        def end(signum, frame):
            try:
                import psutil
                for c in psutil.Process().children(recursive=True):
                    try:
                        c.terminate()
                    except psutil.Error:
                        pass
            finally:
                signal.signal(signum, signal.SIG_DFL)
                os.kill(os.getpid(), signum)
        for s in (signal.SIGHUP, signal.SIGTERM):
            signal.signal(s, end)
        _active = True
        return True
    except (OSError, AttributeError, ValueError, ImportError):
        return False


def _budget_gate():
    """The heat budget's gate for running work (fieldkit/thermal/budget.py), or a gate that never says wait where it is not there."""
    try:
        from ..thermal import budget
        return budget.heat_gate
    except ImportError:
        return lambda label: None


def _ask(gate, label):
    """A broken sensor or budget never stops a scan: it counts as no reason to wait."""
    try:
        return gate(label)
    except Exception:
        return None


def cool_point(label="scan", every_s=5.0, say=print, clock=time.monotonic, sleep=time.sleep, gate=None, _state={"at": 0.0}):
    """Call from a scan loop. Cheap: looks at the heat budget every `every_s` seconds only."""
    now = clock()
    if now - _state["at"] < every_s:
        return False
    _state["at"] = now
    if gate is None:
        gate = _budget_gate()
    said = False
    while True:
        line = _ask(gate, label)
        if not line:
            return said
        if not said:
            say(line.replace("It starts", "It goes on") + " (Ctrl+C stops it)")
            said = True
        sleep(15)
        _state["at"] = clock()


def watch_child(pid, label="scan", every_s=5.0, say=print, gate=None, tree=None, sleep=time.sleep):
    """For a program we cannot edit (gorilla-size, written in Rust): a thread that suspends it and everything it
    started while the heat budget says WAIT and resumes it when it says GO. -> (stop, thread); call stop.set()
    and join when the child is done (it resumes whatever it paused)."""
    import threading
    if gate is None:
        gate = _budget_gate()
    stop = threading.Event()

    from .. import proc

    def each(action):
        for p in (tree or proc.tree)(pid):            # never the desktop, frozen because it names a used-again number
            try:
                getattr(p, action)()
            except Exception:                         # gone already, or not ours to pause
                pass

    def run():
        paused = False
        while not stop.wait(every_s if not paused else 15.0):
            line = _ask(gate, label)
            if line and not paused:
                say(line.replace("It starts", "It goes on") + " (Ctrl+C stops it)")
                each("suspend")
                paused = True
            elif not line and paused:
                each("resume")
                paused = False
        if paused:
            each("resume")
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return stop, t
