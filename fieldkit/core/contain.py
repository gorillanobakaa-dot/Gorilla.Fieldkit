# Version: 1.0.0 · updated 26-10-26
"""Containment: every process the harness starts runs in a container that stops the WHOLE tree, orphans included.

WHY (2026-10-26, goal windows-capabilities): the verifier ran `go test ./...` through PowerShell with
subprocess.run(capture_output, timeout). PowerShell died; go.exe (PID 2672) lived on as an ORPHAN, spinning two cores
for 80 minutes, and it held the output pipes, so the supervisor sat in communicate() with no log line while 8 jobs
waited. kill_tree() walked only LIVE children, so it could not see a grandchild whose parent was gone, and a
non-elevated session could not stop the elevated orphan. The owner had to ask.

    with Container("verify go-test", deadline_s=1800) as c:
        r = c.run(cmd, cwd=..., stdout_path=None)       -> Outcome(status ok|fail|timeout, rc, out, seconds, killed)

Per system:
  Windows  a Job Object with KILL_ON_JOB_CLOSE + DIE_ON_UNHANDLED_EXCEPTION (no Windows Error Reporting dialog to hang
           on). The child starts SUSPENDED, is assigned to the job, then resumed, so not even its first grandchild can
           start outside the job. TerminateJobObject stops every member, orphans included; closing the last handle
           (the supervisor dies) does the same. Nested jobs (Windows 8+) are fine.
  Linux    its own session/process group (killpg catches grandchildren whose parent died), every descendant seen while
           it runs is tracked by (pid, creation time), and a supervisor may become the CHILD SUBREAPER
           (PR_SET_CHILD_SUBREAPER), so orphans re-parent to it instead of init and stay findable.
  macOS    its own process group + the tracked descendants.

Output never goes through a pipe: it goes to files, so a process that outlives its parent cannot block the reader
(failure mode FM-3). The deadline is a WALL deadline; on expiry the container is killed and the Outcome says
"timeout", which is not "fail". When the main process ends, whatever it left running in the container is stopped too
and listed (`leftovers`). The elevated supervisor reaps its own children this way: no other session needs admin.
Every container reports its members to the liveness beacon (fieldkit/core/liveness.py) of the run it belongs to.
Stops by PID and creation time, never by name: nothing outside the container is ever touched.
"""
import os
import signal
import subprocess
from fieldkit import proc as fkproc
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from fieldkit.core.settings import load_yaml

class _LazyPsutil:
    """psutil, imported on first use (R7, 2026-12-13: the import cost ~14 ms on every PreToolUse hook, which never
    reads a process). `if not psutil` is "psutil is missing"; any attribute loads the real module."""
    def _real(self):
        real = self.__dict__.get("_mod", False)
        if real is False:
            try:
                import psutil as real
            except ImportError:             # pragma: no cover - psutil is a requirement; the job object needs none
                real = None
            self.__dict__["_mod"] = real
        return real

    def __bool__(self):
        return self._real() is not None

    def __getattr__(self, name):
        real = self._real()
        if real is None:
            raise AttributeError(name)
        return getattr(real, name)


psutil = _LazyPsutil()

IS_WIN = os.name == "nt"
POLL_S = 1.0                            # how often a waiting container looks at its tree
# 2026-12-09: durations use time.perf_counter(): on Windows time.monotonic() ticks in about 15.6 ms, so a quick command
# read 0.0 s and the e2e-many check that every command took time failed (PR 967).
IDLE_CPU_S = 2.0                        # CPU seconds within the idle window that still count as progress
BUSY_CORES = 0.5                        # FM-10: a lone step process above this share of a core, silent, is a spin
TAIL_KEEP = 8000                       # characters of output kept on disk after a timeout or a stall
CT_TOL = 0.05
TRACK_S = 15.0                          # P37: the full tree walk runs at most this often (a tick is POLL_S; kill/close walk fresh)


@dataclass
class Outcome:
    status: str                          # ok | fail | timeout | error
    rc: int
    out: str = ""
    err: str = ""
    seconds: float = 0.0
    pid: int = None
    killed: list = field(default_factory=list)     # [pid, ...] stopped by the container
    leftovers: list = field(default_factory=list)  # [pid, ...] still running after the main process ended
    contained: bool = True               # False: the system refused the container (reported, never hidden)
    why: str = ""
    tail_file: str = None                # timeout/stall: the last output, kept on disk (state/liveness/tails)

    @property
    def ok(self):
        return self.status == "ok"

    @property
    def timed_out(self):
        return self.status in ("timeout", "stalled")

    @property
    def stalled(self):
        return self.status == "stalled"

    def as_dict(self):
        return {"status": self.status, "rc": self.rc, "seconds": round(self.seconds, 2), "pid": self.pid,
                "killed": self.killed, "leftovers": self.leftovers, "contained": self.contained, "why": self.why}


def parents(ps=None):
    """-> {pid: ppid} of the whole computer in one read, or None (then ask psutil for "ppid"). On Windows psutil's own
    ppid() reads the whole table again for EVERY process: 3.6 s for 376 processes, 0.009 s this way (2026-12-24)."""
    if sys.platform != "win32":
        return None                                    # /proc: one small file per process, already fast
    try:
        return dict((ps or psutil)._ppid_map()) or None        # what Process.children() uses; not public, so never relied on
    except Exception:  # noqa: BLE001
        return None


def process_table(attrs):
    """The `info` of every process, as psutil.process_iter(attrs) gives it, with the parents read once. A process
    that is not in that one read (it just started) is left out: a guessed parent could stop a live process."""
    ppids = parents() if "ppid" in attrs else None
    for p in psutil.process_iter([a for a in {"pid": 1, **dict.fromkeys(attrs)} if not (ppids and a == "ppid")]):
        if not ppids:
            yield p.info
        elif p.info["pid"] in ppids:
            yield {**p.info, "ppid": ppids[p.info["pid"]]}


def is_zombie(p):
    """Has it ended without its parent noticing? Windows has no such thing, and asking there costs 5 ms a process."""
    return sys.platform != "win32" and p.status() == psutil.STATUS_ZOMBIE


def ctime(pid):
    """Creation time of a live PID (psutil seconds), None when it is gone or a zombie."""
    if not psutil:
        return None
    try:
        p = psutil.Process(int(pid))
        if is_zombie(p):
            return None
        return round(p.create_time(), 3)
    except (psutil.Error, ValueError, OSError):
        return None


def _start_time(pid):
    """Creation time of our own just-started child, zombie or not (a fast child may already have exited)."""
    if not psutil:
        return None
    try:
        return round(psutil.Process(int(pid)).create_time(), 3)
    except (psutil.Error, ValueError, OSError):
        return None


def same(pid, ct):
    """True only when PID is alive AND was created at ct: a reused number is never ours."""
    now = ctime(pid)
    return now is not None and ct is not None and abs(now - float(ct)) <= CT_TOL


# 2026-12-11: a reused parent PID made the walk adopt system trees (svchost, csrss, the fan control) and liveness
# killed what it could every minute; Explorer crashed 13 times. These names are never stopped, whatever a record says.
_FALLBACK_PROTECTED = ("explorer", "sihost", "dwm", "csrss", "winlogon", "wininit", "services", "svchost", "lsass",
                       "smss", "tpfancontrol", "systemd", "init", "launchd")
_PROTECTED = None


def _norm(name):
    n = str(name or "").strip().lower()
    return n[:-4] if n.endswith(".exe") else n


def protected_names():
    """-> the set of process names never stopped: core/protected_processes.yaml + fieldkit.local.json
    protected_processes. Fails closed: an unreadable data file still protects the fallback list."""
    global _PROTECTED
    if _PROTECTED is None:
        names = set(_FALLBACK_PROTECTED)
        try:
            data = load_yaml((Path(__file__).with_name("protected_processes.yaml")).read_text(encoding="utf-8"))
            names |= {_norm(n) for n in (data or {}).get("protected") or []}
        except Exception:  # noqa: BLE001 - fail closed on the fallback list
            pass
        try:
            import json
            from fieldkit.handoff import find_local_json
            f = find_local_json()
            if f:
                names |= {_norm(n) for n in json.loads(f.read_text(encoding="utf-8")).get("protected_processes") or []}
        except Exception:  # noqa: BLE001
            pass
        _PROTECTED = frozenset(n for n in names if n)
    return _PROTECTED


def is_protected(name):
    return _norm(name) in protected_names()


def _proc_name(pid):
    try:
        return psutil.Process(int(pid)).name()
    except Exception:  # noqa: BLE001
        return None


# ---- Windows: the job object ------------------------------------------------------------------------------------
class _Job:
    KILL_ON_JOB_CLOSE = 0x2000
    DIE_ON_UNHANDLED_EXCEPTION = 0x400
    EXTENDED_LIMIT = 9
    BASIC_ACCOUNTING = 1
    PID_LIST = 3
    CREATE_SUSPENDED = 0x4

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        k.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        k.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                ctypes.c_void_p)
        k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        k.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.k = k
        self.nt = ctypes.WinDLL("ntdll")
        self.nt.NtResumeProcess.argtypes = (wintypes.HANDLE,)
        self.h = k.CreateJobObjectW(None, None)
        if not self.h:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXT(ctypes.Structure):
            _fields_ = [("Basic", BASIC), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]
        info = EXT()
        info.Basic.LimitFlags = self.KILL_ON_JOB_CLOSE | self.DIE_ON_UNHANDLED_EXCEPTION
        if not k.SetInformationJobObject(self.h, self.EXTENDED_LIMIT, ctypes.byref(info), ctypes.sizeof(info)):
            err = ctypes.get_last_error()
            k.CloseHandle(self.h)
            raise OSError(err, "SetInformationJobObject failed")

    def assign(self, handle):
        return bool(self.k.AssignProcessToJobObject(self.h, int(handle)))

    def resume(self, handle):
        return self.nt.NtResumeProcess(int(handle)) == 0

    def pids(self):
        ct = self.ct
        n = 256
        while True:
            class LIST(ct.Structure):
                _fields_ = [("Assigned", self.wt.DWORD), ("InList", self.wt.DWORD), ("Ids", ct.c_size_t * n)]
            buf = LIST()
            if self.k.QueryInformationJobObject(self.h, self.PID_LIST, ct.byref(buf), ct.sizeof(buf), None):
                return [int(buf.Ids[i]) for i in range(buf.InList)]
            if ct.get_last_error() == 234 and n < 65536:     # ERROR_MORE_DATA
                n *= 4
                continue
            return []

    def terminate(self, code=1):
        return bool(self.k.TerminateJobObject(self.h, code))

    def close(self):
        if self.h:
            self.k.CloseHandle(self.h)          # KILL_ON_JOB_CLOSE: anything still inside dies now
            self.h = None


# ---- Linux: the child subreaper ---------------------------------------------------------------------------------
_SUBREAPER = False


def enable_subreaper():
    """Linux: make THIS process the child subreaper, so its descendants' orphans re-parent to it (not to init) and the
    container can still find and stop them. -> True when set. A no-op elsewhere. Called by every supervisor."""
    global _SUBREAPER
    if not sys.platform.startswith("linux"):
        return False
    if _SUBREAPER:
        return True
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        _SUBREAPER = libc.prctl(36, 1, 0, 0, 0) == 0          # PR_SET_CHILD_SUBREAPER
        if _SUBREAPER:
            _hook_popen()
    except (OSError, AttributeError):
        _SUBREAPER = False
    return _SUBREAPER


_DIRECT = {}                                 # pid -> creation time of every Popen child of this process


def _note_direct(pid):
    ct = _start_time(pid)
    if len(_DIRECT) > 4096:                  # forget the oldest half: a reused pid is told apart by its creation time
        for k in list(_DIRECT)[:2048]:
            _DIRECT.pop(k, None)
    _DIRECT[pid] = ct


def _hook_popen():
    """Record every Popen child of this process, so the reaper never takes the exit status of a child whose owner
    (a Popen, in any thread) still waits for it. Only RE-PARENTED orphans (not started by this process) are reaped."""
    if getattr(subprocess.Popen, "_fk_hooked", False):
        return
    orig = subprocess.Popen.__init__

    def init(self, *a, **kw):
        orig(self, *a, **kw)
        pid = getattr(self, "pid", None)
        if pid:
            _note_direct(pid)
    subprocess.Popen.__init__ = init
    subprocess.Popen._fk_hooked = True


def same_start(pid, ct):
    now = _start_time(pid)
    return now is not None and ct is not None and abs(now - float(ct)) <= CT_TOL


def _direct(pid):
    return pid in _DIRECT and (_DIRECT[pid] is None or same_start(pid, _DIRECT[pid]))


def reap_orphans():
    """Linux subreaper: collect every exited, re-parented descendant (a hook, a tool shell...), so zombies stay ~0
    all job long (P37: 8313 of them made the runner burn 80 % of a core). waitid(WNOWAIT) peeks at the next zombie
    child without taking it: a Popen child of ours is left to its owner (it would lose its exit status), anything
    else is reaped. Costs nothing per call when there is no zombie. -> how many were reaped."""
    if not _SUBREAPER:
        return 0
    n = 0
    while n < 100_000:
        try:
            r = os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        except (ChildProcessError, OSError):
            break
        if r is None or not r.si_pid:
            break
        if _direct(r.si_pid):
            break                       # its owner collects it on the next poll
        try:
            if os.waitpid(r.si_pid, os.WNOHANG)[0]:
                n += 1
                continue
        except (ChildProcessError, OSError):
            pass
        break
    return n


def _kids_sig(pid):
    """Linux: the direct children of a process, from /proc/<pid>/task/*/children (a few small reads, no table walk).
    None where /proc has no such file (kernel without CONFIG_PROC_CHILDREN, other systems)."""
    try:
        out = []
        for t in os.listdir(f"/proc/{pid}/task"):
            with open(f"/proc/{pid}/task/{t}/children", "rb") as f:
                out.append(f.read())
        return b" ".join(out)
    except (OSError, ValueError):
        return None


def zombie_children(pid=None):
    """-> how many zombie direct children a process has (psutil; the check in `fieldkit liveness` and the tests)."""
    if not psutil:
        return 0
    try:
        return sum(1 for c in psutil.Process(pid or os.getpid()).children() if c.status() == psutil.STATUS_ZOMBIE)
    except psutil.Error:
        return 0


def _scan_proc():
    """Linux: {pid: (ppid, pgrp, state, creation time)} for the whole machine from /proc/*/stat, lean (psutil's
    process_iter costs ~1 s over 13 000 processes)."""
    out = {}
    try:
        boot = psutil.boot_time()
        hz = os.sysconf("SC_CLK_TCK")
        names = os.listdir("/proc")
    except (OSError, ValueError, AttributeError):
        return None
    for nm in names:
        if not nm.isdigit():
            continue
        try:
            with open(f"/proc/{nm}/stat", "rb") as f:
                raw = f.read().decode("utf-8", "replace")
            f2 = raw[raw.rindex(")") + 2:].split()
            out[int(nm)] = (int(f2[1]), int(f2[2]), f2[0], round(boot + int(f2[19]) / hz, 3))
        except (OSError, ValueError, IndexError):
            continue
    return out


def _children_sig(root):
    """Linux: the direct children of the container's root and of THIS process (the subreaper: every re-parented orphan
    lands here), read from /proc/<pid>/task/*/children: a few tiny files, no walk. A change means a member was born or
    re-parented since the last walk, so the cached snapshot is stale. None where /proc has no such file (the snapshot
    then ages out by TRACK_S only)."""
    if not sys.platform.startswith("linux"):
        return None
    out = []
    for pid in {root, os.getpid()} - {None}:
        try:
            for t in os.listdir(f"/proc/{pid}/task"):
                with open(f"/proc/{pid}/task/{t}/children", "rb") as f:
                    out.append(f.read())
        except OSError:
            continue
    return tuple(out)


# ---- the container ----------------------------------------------------------------------------------------------
class Container:
    """One container per started command. Use as a context manager, or call close() (which stops what is left)."""

    def __init__(self, label="", deadline_s=None, beacon=None, keep_leftovers=False):
        self.label = label
        self.deadline_s = deadline_s
        self.beacon = beacon
        self.keep_leftovers = keep_leftovers
        self.job = None
        self.contained = True
        self.why = ""
        self.root = None
        self.root_ct = None
        self.tracked = {}                 # pid -> creation time: every descendant ever seen
        self.killed = []
        self.sid = None                   # this container's step in the beacon
        self._lock = threading.Lock()
        self._snap_at = 0.0               # when members() last walked the process table
        self._snap = {}
        self._dirty = False               # an event (root exit, a reaped orphan) made the snapshot stale
        self._sig = None                  # children signature at the last walk (Linux)

    # -- start
    def popen(self, cmd, **kw):
        """subprocess.Popen inside the container. stdin/stdout/stderr as the caller gives them (files, DEVNULL)."""
        if IS_WIN:
            try:
                self.job = self.job or _Job()
            except OSError as e:
                self.contained, self.why = False, f"no job object: {e}"
            flags = fkproc.windowless_flags(kw.pop("creationflags", 0))   # a background job has no console to give
            if self.job:
                flags |= _Job.CREATE_SUSPENDED
            p = subprocess.Popen(cmd, creationflags=flags, **kw)
            if self.job:
                if not self.job.assign(p._handle):
                    self.contained, self.why = False, "AssignProcessToJobObject refused; tree kill only"
                self.job.resume(p._handle)
        else:
            kw.setdefault("start_new_session", True)
            p = subprocess.Popen(cmd, **kw)
        self.root = p.pid
        self.root_ct = _start_time(p.pid)          # our own child: its creation time even if it already exited
        self.tracked[p.pid] = self.root_ct
        self.track()
        return p

    # -- what is inside
    def members(self, fresh=True):
        """-> {pid: ctime} of the live processes in this container now. fresh=False: the last walk when it is younger
        than TRACK_S (the supervisor's per-second tick; the walk costs time in proportion to every process on the
        machine). kill() and close() always walk fresh."""
        now = time.monotonic()
        if not fresh and self._snap and now - self._snap_at < TRACK_S and not self._dirty and not self._changed():
            return dict(self._snap)
        self._sig, self._dirty = self._signature(), False
        out = self._walk()
        self._snap, self._snap_at = out, time.monotonic()
        return dict(out)

    def _signature(self):
        """What changes when membership can have changed: our own direct children (a re-parented orphan appears
        there under the subreaper) and the root's. None = cannot tell (then only the TRACK_S age refreshes)."""
        if not sys.platform.startswith("linux") or self.root is None:
            return None
        a, b = _kids_sig(os.getpid()), _kids_sig(self.root)
        return None if a is None and b is None else (a, b)

    def _changed(self):
        sig = self._signature()
        return sig is not None and sig != self._sig

    def _walk(self):
        out = {}
        if self.job:
            for pid in self.job.pids():
                c = ctime(pid)
                if c is not None:
                    out[pid] = c
        if not psutil or self.root is None:
            return out
        # ONE pass over the process table, then plain dictionary work (was: a full pass per tracked pid).
        table, kids, pgrp = {}, {}, {}
        scan = _scan_proc() if sys.platform.startswith("linux") else None
        if scan is not None:
            for pid, (ppid, pg, st, ct) in scan.items():
                if st in ("Z", "X"):
                    continue
                table[pid], pgrp[pid] = ct, pg
                kids.setdefault(ppid, []).append(pid)
        else:
            # Windows has no zombies, and psutil's "status" there takes a whole-system snapshot PER process:
            # 2.1 s per walk instead of 0.02 s (2026-11-17, 241 processes). Each patch.exe step in replay/set-proof
            # walks several times, so set-proof over ~1350 patches ran for hours and the pre-push hook looked hung.
            attrs = ["pid", "ppid", "create_time"] if IS_WIN else ["pid", "ppid", "create_time", "status"]
            try:
                for i in process_table(attrs):
                    if i.get("status") == psutil.STATUS_ZOMBIE or i.get("create_time") is None:
                        continue
                    table[i["pid"]] = round(i["create_time"], 3)
                    kids.setdefault(i["ppid"], []).append(i["pid"])
            except psutil.Error:
                pass

        def alive(pid, ct):
            now = table.get(pid)
            return now is not None and ct is not None and abs(now - float(ct)) <= CT_TOL

        def below(pid):
            stack = [pid]
            while stack:
                par = stack.pop()
                for ch in kids.get(par, ()):
                    # PPID reuse guard: a "child" created before its parent belonged to an earlier owner of that PID
                    if ch not in out and table[ch] >= table.get(par, float("inf")) - CT_TOL:
                        out[ch] = table[ch]
                        stack.append(ch)
        if alive(self.root, self.root_ct):
            below(self.root)
        if not IS_WIN:
            for pid in table:
                try:
                    pg = pgrp[pid] if pid in pgrp else os.getpgid(pid)
                except OSError:
                    continue
                if pg == self.root:
                    out[pid] = table[pid]
        with self._lock:
            for pid, c in list(self.tracked.items()):
                if alive(pid, c):
                    out[pid] = table[pid]
                    below(pid)
                elif pid != self.root:
                    self.tracked.pop(pid, None)     # gone for good: the pile must not grow with the job's age
        return out

    def track(self, stale=False):
        """Record every live member (pid + creation time) and tell the beacon. -> the members. stale=True: membership
        can have changed since the last walk (the root exited, a re-parented child was reaped): walk fresh."""
        if stale:
            self._dirty = True
        m = self.members(fresh=False)
        with self._lock:
            new = {p: c for p, c in m.items() if p not in self.tracked}
            self.tracked.update(new)
        if self.beacon is not None and new:
            try:
                self.beacon.add_members(new, self.sid)
            except Exception:  # noqa: BLE001 - the beacon is a report, never a reason to fail the run
                pass
        return m

    # -- stop
    def kill(self, why="stopped"):
        """Stop every member (orphans included). -> the PIDs stopped. Never anything outside the container."""
        live = self.members()
        if self.job:
            self.job.terminate(1)
        if not IS_WIN and self.root is not None:
            try:
                os.killpg(self.root, signal.SIGKILL)   # the group id exists only while a member lives: never reused
            except OSError:
                pass
        for pid, c in live.items():
            if same(pid, c) and not is_protected(_proc_name(pid)):
                try:
                    if bool(psutil):
                        psutil.Process(pid).kill()
                    else:
                        os.kill(pid, signal.SIGKILL)
                except Exception:  # noqa: BLE001 - access denied is reported by the liveness check
                    pass
        if bool(psutil) and live:
            try:
                psutil.wait_procs([psutil.Process(p) for p in live if ctime(p) is not None], timeout=5)
            except psutil.Error:
                pass
        self._reap(live)
        with self._lock:
            self.killed += [p for p in live if p not in self.killed]
        return sorted(live)

    def _reap(self, pids):
        """Linux subreaper: collect the exit status of re-parented orphans we stopped (never a Popen's own child)."""
        if IS_WIN:
            return
        for pid in pids:
            if pid == self.root:
                continue
            try:
                os.waitpid(pid, os.WNOHANG)
            except (ChildProcessError, OSError):
                pass

    def close(self):
        left = []
        if not self.keep_leftovers:
            if self.members():
                left = self.kill("leftover")
        if self.job:
            self.job.close()
            self.job = None
        if self.beacon is not None and self.sid is not None:
            try:
                self.beacon.clear_step(self.sid)
            except Exception:  # noqa: BLE001
                pass
            self.sid = None
        return left

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def open_step(self, cmd, deadline_s):
        """Tell the beacon a step with this deadline is open (it reports the step when overdue, never stops it)."""
        if self.beacon is not None and self.sid is None:
            try:
                self.sid = self.beacon.set_step(self.label or str(cmd)[:120], deadline_s)
            except Exception:  # noqa: BLE001
                self.sid = None

    # -- run to the end, or to the deadline
    def run(self, cmd, cwd=None, env=None, stdin_text=None, stdout_path=None, merge=False, deadline_s=None,
            on_tick=None, popen=None, keep_tail=200_000, idle_s=None, busy_s=None, on_busy=None, stdin_path=None,
            moving=False, stop=None):
        """Run cmd to completion or its wall deadline. Output to files, never pipes (FM-3). -> Outcome.
        stop: asked each tick; the words it returns are the caller's PROOF that the run cannot end by itself (never
        time alone): the container is stopped, status "stalled", and those words are the why.
        moving: deadline_s is how long it may make no progress, not how long it may take (_Limit).
        stdin: stdin_text, else the file stdin_path (bytes, P29 core/childrun), else DEVNULL - never a terminal.
        idle_s (FM-9, the silent stall): no PROGRESS for that long (its output did not grow AND its processes used
        less than IDLE_CPU_S of CPU) stops the container: status "stalled", the output tail kept on disk
        (Outcome.tail_file), the stall logged, put in the ROOM and shown by `fieldkit liveness check`.
        busy_s (FM-10, BUSY-NO-CHILDREN): the step's root process alone, no child, over BUSY_CORES of a core and no
        new output for that long is a spin (a hung go.exe): on_busy "kill" (default) stops it like a stall, "warn"
        puts one ROOM line. With busy_s None the label is looked up in fieldkit.local.json liveness.busy_steps."""
        deadline_s = deadline_s if deadline_s is not None else self.deadline_s
        if busy_s is None:
            busy_s, on_busy = busy_for(self.label)
        if popen is not None and popen is not subprocess.Popen and popen is not fkproc.Popen:
            return _run_seam(popen, cmd, cwd, env, stdin_text, deadline_s)
        tmp = Path(tempfile.mkdtemp(prefix="fk-contain-"))
        out_p = Path(stdout_path) if stdout_path else tmp / "out.txt"
        err_p = out_p if merge else tmp / "err.txt"
        in_p = tmp / "in.txt"
        t0 = time.perf_counter()
        self.open_step(cmd, deadline_s)
        try:
            if stdin_text is not None:
                in_p.write_text(stdin_text, encoding="utf-8")
            fin = (open(in_p, "rb") if stdin_text is not None
                   else open(stdin_path, "rb") if stdin_path is not None else subprocess.DEVNULL)
            fout = open(out_p, "ab" if stdout_path else "wb")
            ferr = fout if merge else open(err_p, "wb")
            try:
                try:
                    p = self.popen([str(c) for c in cmd], cwd=cwd, env=env, stdin=fin, stdout=fout, stderr=ferr)
                except OSError as e:
                    return Outcome("error", 127, err=f"could not start: {e}", contained=self.contained,
                                   why=f"could not start: {e}")
                if on_tick:
                    on_tick()
                status, rc = None, None
                warned, busy_why, stall_noted = False, "", False
                prog, limit = _Progress(self, (out_p, err_p), idle_s), _Limit(deadline_s, moving)
                while True:
                    left = limit.left()
                    try:
                        rc = p.wait(timeout=POLL_S if left is None else max(0.0, min(POLL_S, left)))
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    self.track(stale=bool(reap_orphans()))
                    if on_tick:
                        try:
                            on_tick()
                        except Exception:  # noqa: BLE001
                            pass
                    proof = stop() if stop else ""
                    if proof:
                        busy_why = proof
                        self.kill("stuck")
                        try:
                            p.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            p.kill()
                        status, rc = "stalled", 124
                        break
                    spin = prog.spinning(busy_s)
                    if spin and (on_busy or "kill") == "warn":
                        if not warned:
                            warned = True
                            _report_stall(self.label, spin, None)
                    elif prog.stalled() and not spin:
                        # silence alone is not proof of a stall (owner 2026-12-11, docs/LONG-HORIZON-TIMERS.md): a worker
                        # waiting for CI behind 1,000 PRs prints nothing for hours. Say so once, keep running; the
                        # wall deadline below is the run-time budget.
                        if not stall_noted:
                            stall_noted = True
                            _report_stall(self.label, f"no progress for {idle_s:.0f} s: left running, slow is not stuck", None)
                    elif spin:
                        busy_why = spin
                        self.kill("busy")
                        try:
                            p.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            p.kill()
                        status, rc = "stalled", 124
                        break
                    if limit.passed(p.pid):
                        self.kill("deadline")
                        try:
                            p.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            p.kill()
                        status, rc = "timeout", 124
                        break
                leftovers = []
                if status is None:
                    self.track(stale=True)          # the root just exited: its orphans are the leftovers
                    live = {k: v for k, v in self.members().items() if k != p.pid}
                    if live and not self.keep_leftovers:
                        leftovers = self.kill("leftover")
                    elif live:
                        leftovers = sorted(live)
                    status = "ok" if rc == 0 else "fail"
            finally:
                for f in {id(fout): fout, id(ferr): ferr}.values():
                    f.close()
                if fin is not subprocess.DEVNULL:
                    fin.close()
            reap_orphans()
            out = _tail(out_p, keep_tail)
            err = "" if merge else _tail(err_p, keep_tail)
            why = (f"wall deadline {deadline_s:.0f} s passed: the container was stopped "
                   f"({len(self.killed)} process(es))") if status == "timeout" else ""
            if status == "stalled" and not busy_why:
                why = (f"STALL: no progress for {idle_s:.0f} s (no output, under {IDLE_CPU_S} s CPU): the container "
                       f"was stopped ({len(self.killed)} process(es))")
            if status == "stalled" and busy_why:
                why = f"{busy_why}: the container was stopped ({len(self.killed)} process(es))"
            if leftovers:
                why = f"{len(leftovers)} process(es) left running by it were stopped: {leftovers}"
            o = Outcome(status, rc, out, err, time.perf_counter() - t0, p.pid, list(self.killed), leftovers,
                        self.contained, why or self.why)
            if status in ("timeout", "stalled"):
                o.tail_file = keep_tail_file(self.label, out, err, why)
                if status == "stalled":
                    _report_stall(self.label, why, o.tail_file)
            return o
        finally:
            for f in (tmp / "out.txt", tmp / "err.txt", in_p):
                try:
                    f.unlink()
                except OSError:
                    pass
            try:
                tmp.rmdir()
            except OSError:
                pass


class _Limit:
    """When a run is over its time. A plain limit is a wall. With `moving` it is how long the program may make NO progress
    (its CPU and bytes, fieldkit.proc.progress): a slow build on an old disk is work, not a hang. A program that uses
    CPU for ever is stopped by `busy_s`, never by this."""

    def __init__(self, seconds, moving=False, look=30.0, clock=time.perf_counter, sample=None):
        self.seconds, self.moving, self.look, self.clock = seconds, moving, look, clock
        self.sample, self.seen = sample or fkproc.progress, None
        self.end = clock() + seconds if seconds else None

    def left(self):
        return None if self.end is None else self.end - self.clock()

    def passed(self, pid):
        if self.end is None or self.clock() < self.end:
            return False
        if not self.moving:
            return True
        now = self.sample(pid)
        if self.seen is not None and now == self.seen:
            return True
        # the first look has nothing to compare with: look again soon, then once per limit
        self.end = self.clock() + (min(self.look, self.seconds) if self.seen is None else self.seconds)
        self.seen = now
        return False


class _Progress:
    """Progress of a running container: its output files grew, or its members used CPU. -> stalled() when neither
    happened for idle_s. Also tells the beacon when progress was last seen (liveness reads it)."""

    def __init__(self, c, paths, idle_s):
        self.c, self.paths, self.idle_s = c, [Path(x) for x in dict.fromkeys(paths)], idle_s
        self.size, self.cpu = self._size(), self._cpu()
        self.at = time.monotonic()
        self.b_size, self.b_cpu, self.b_at = self.size, self.cpu, self.at
        self.told = 0.0
        self._beacon(force=True)

    def _size(self):
        n = 0
        for x in self.paths:
            try:
                n += x.stat().st_size
            except OSError:
                pass
        return n

    def _cpu(self):
        if not psutil:
            return 0.0
        t = 0.0
        for pid in self.c.members(fresh=False):
            try:
                ct = psutil.Process(pid).cpu_times()
                t += ct.user + ct.system
            except psutil.Error:
                pass
        return t

    def _beacon(self, force=False):
        b = self.c.beacon
        if b is None or self.c.sid is None or not self.idle_s:
            return
        now = time.monotonic()
        if force or now - self.told >= 30:
            self.told = now
            try:
                b.progress(self.c.sid, time.time() - (now - self.at), self.idle_s)
            except Exception:  # noqa: BLE001
                pass

    def spinning(self, busy_s):
        """FM-10: -> a reason when the root process runs alone (no child), above BUSY_CORES of a core, with no new
        output for busy_s; else "". The window restarts on new output or when a child appears."""
        if not busy_s or not psutil:
            return ""
        size, cpu, now = self._size(), self._cpu(), time.monotonic()
        alone = len([p for p in self.c.members(fresh=False) if not _console_host(p)]) <= 1
        if size > self.b_size or not alone:
            self.b_size, self.b_cpu, self.b_at = size, cpu, now
            return ""
        span = now - self.b_at
        if span >= busy_s and (cpu - self.b_cpu) / span > BUSY_CORES:
            return (f"BUSY-NO-CHILDREN: the step's only process used {(cpu - self.b_cpu) / span:.1f} cores for "
                    f"{span:.0f} s with no output and no child")
        return ""

    def stalled(self):
        if not self.idle_s:
            return False
        size, cpu = self._size(), self._cpu()
        if size > self.size or abs(cpu - self.cpu) >= IDLE_CPU_S:     # abs: the total falls when a child ends
            self.size, self.cpu, self.at = size, cpu, time.monotonic()
        self._beacon()
        return time.monotonic() - self.at >= self.idle_s


def _console_host(pid):
    """Windows gives a console program started without a console its own conhost.exe child (every CI runner): that
    is the console, not work the step started, so FM-10 does not count it as a child."""
    if not IS_WIN or not psutil:
        return False
    try:
        return psutil.Process(pid).name().lower() == "conhost.exe"
    except psutil.Error:
        return False


def busy_for(label):
    """-> (busy_s, on_busy) for a step label from fieldkit.local.json liveness.busy_steps, e.g.
    {"verify go-test*": {"busy_minutes": 5, "on_busy": "kill"}}; (None, None) when none matches."""
    import fnmatch
    try:
        from . import settings
        cfg = (settings.local_settings().get("liveness") or {}).get("busy_steps") or {}
    except Exception:  # noqa: BLE001
        return None, None
    for pat, v in cfg.items():
        if fnmatch.fnmatch(label or "", pat) and v.get("busy_minutes"):
            return 60 * float(v["busy_minutes"]), v.get("on_busy") or "kill"
    return None, None


def keep_tail_file(label, out, err, why):
    """The last output of a run that timed out or stalled, kept on disk. -> its path (None when it cannot be written)."""
    try:
        from . import liveness
        d = liveness.state_dir() / "tails"
        d.mkdir(parents=True, exist_ok=True)
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in (label or "run"))[:60]
        p = d / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{safe}.txt"
        p.write_text(f"{why}\n--- stdout (tail) ---\n{(out or '')[-TAIL_KEEP:]}\n--- stderr (tail) ---\n"
                     f"{(err or '')[-TAIL_KEEP:]}\n", encoding="utf-8")
        return str(p)
    except OSError:
        return None


def _report_stall(label, why, tail_file):
    """A stall reaches the command post, not only a log: actions.jsonl + one ROOM line every session sees."""
    try:
        from . import liveness
        liveness.log_action({"kind": "stall", "run": label, "why": why, "tail": tail_file})
        liveness.room_line("stop", f"STALL {label}: {why}; tail {tail_file}")
    except Exception:  # noqa: BLE001
        pass


def _tail(p, n):
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - n))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def _run_seam(popen, cmd, cwd, env, stdin_text, deadline_s):
    """A test's fake Popen: the old communicate() contract, so callers keep one code path."""
    t0 = time.perf_counter()
    p = popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
              text=True, encoding="utf-8", errors="replace")
    try:
        so, se = p.communicate(stdin_text, timeout=deadline_s)
    except subprocess.TimeoutExpired:
        return Outcome("timeout", 124, "", "", time.perf_counter() - t0, getattr(p, "pid", None))
    rc = p.returncode
    return Outcome("ok" if rc == 0 else "fail", rc, so or "", se or "", time.perf_counter() - t0, getattr(p, "pid", None))


def run(cmd, label="", deadline_s=None, beacon=None, **kw):
    """One command in its own container. -> Outcome. The beacon defaults to this process's current run."""
    if beacon is None:
        from . import liveness
        beacon = liveness.current()
    with Container(label or str(cmd)[:120], deadline_s, beacon) as c:
        return c.run(cmd, **kw)


def main(argv=None):
    """python -m fieldkit.core.contain [--deadline S] [--label L] -- CMD ...: the command in a container, its own
    console output kept (no capture). Exit = the command's code, 124 on the deadline."""
    import argparse
    argv = sys.argv[1:] if argv is None else list(argv)
    if "--" not in argv:
        print("usage: python -m fieldkit.core.contain [--deadline S] [--label L] -- CMD ...")
        return 2
    i = argv.index("--")
    ap = argparse.ArgumentParser(prog="python -m fieldkit.core.contain")
    ap.add_argument("--deadline", type=float, default=None)
    ap.add_argument("--label", default="")
    a = ap.parse_args(argv[:i])
    return wait_inherit(argv[i + 1:], a.label, a.deadline)


def wait_inherit(cmd, label="", deadline_s=None, on_tick=None):
    """Run cmd in a container with the caller's console (stdin/stdout/stderr inherited). -> exit code; 124 when it made
    no progress for deadline_s, after the whole tree was stopped. A build that still moves is never stopped."""
    from . import liveness
    with Container(label or " ".join(map(str, cmd))[:120], deadline_s, liveness.current()) as c:
        c.open_step(cmd, deadline_s)
        try:
            # Windows: a child started with no stdio arguments gets no handle of a REDIRECTED parent (a file or pipe,
            # as in a git hook run with `>out 2>&1`): its output vanished and the caller saw a silent non-zero exit
            # (2026-11-23, CI: hook tests). Pass the caller's own fds explicitly when they are open.
            std = {}
            for name, fd in (("stdin", 0), ("stdout", 1), ("stderr", 2)):
                try:
                    os.fstat(fd)
                    std[name] = fd
                except OSError:
                    pass
            p = c.popen([str(x) for x in cmd], **std)
        except OSError as e:
            print(f"[fieldkit] could not start {cmd[0]}: {e}", file=sys.stderr)
            return 127
        limit = _Limit(deadline_s, moving=True)
        while True:
            try:
                rc = p.wait(timeout=POLL_S)
                return rc
            except subprocess.TimeoutExpired:
                c.track(stale=bool(reap_orphans()))
                if on_tick:
                    on_tick()
                if limit.passed(p.pid):
                    killed = c.kill("deadline")
                    print(f"[fieldkit] TIMEOUT: {label or cmd[0]} made no progress for {deadline_s:.0f} s; "
                          f"stopped {len(killed)} process(es) {killed}", file=sys.stderr)
                    try:
                        p.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        pass
                    return 124
            except KeyboardInterrupt:
                c.kill("interrupted")
                raise


if __name__ == "__main__":
    sys.exit(main())
