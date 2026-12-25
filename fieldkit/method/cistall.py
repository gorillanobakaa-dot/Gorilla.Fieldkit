# Version: 1.0.0 · updated 26-12-13-02-00
"""CI stall watchdog: a test is killed only when it shows NO PROGRESS, never because it is slow (plan row W3).

A pytest plugin (`-p fieldkit.method.cistall`). It replaces the old fixed per-test limit (pytest-timeout), which killed
a slow test that was still working and turned it into a false red.

Progress = the test process (and its child processes) used CPU time, or the test changed. A test that sleeps or is
deadlocked uses none: after `idle` seconds the watchdog dumps every thread's stack (faulthandler), prints a
`+++++ Timeout +++++` line (the marker `cihang.hung_node` reads) and ends the process, so the shard is re-run once.
A slow test that keeps computing runs on, up to the job's own timeout-minutes. A time limit only lets the WAITER give up
(rules/CORE.md LONG HORIZON); it never fails work that is progressing.

Config: env FIELDKIT_STALL_IDLE (seconds), FIELDKIT_STALL_POLL (sample interval).
"""
import faulthandler
import os
import sys
import threading
import time

try:
    import psutil
except ImportError:                                   # pragma: no cover - psutil is a declared dependency
    psutil = None

# -p plugins are imported before pytest captures fd 2: a copy taken now still reaches the job log. The dump written to
# the captured stderr was lost with os._exit, so a stalled worker showed only "node down" (main, 2026-12-23).
try:
    REAL_STDERR = os.fdopen(os.dup(2), "w", encoding="utf-8", errors="replace")
except OSError:                                       # pragma: no cover - no stderr at all
    REAL_STDERR = sys.stderr

CPU_EPSILON = 0.05                                    # seconds of CPU per sample that count as "working"


def cpu_seconds(pid=None):
    """-> CPU seconds used by this process and all its descendants (the subprocesses a test runs count as its work)."""
    if psutil is None:
        return time.process_time()
    try:
        proc = psutil.Process(pid or os.getpid())
        total = sum(proc.cpu_times()[:2])
        for child in proc.children(recursive=True):
            try:
                total += sum(child.cpu_times()[:2])
            except psutil.Error:
                pass
        return total
    except psutil.Error:
        return time.process_time()


def programs(pid=None):
    """-> one line for every program the test started that still lives: its number, state, what the kernel says it waits
    in (Linux) and its command. A test that only waits for a program has nothing in its own stack to explain it."""
    out = []
    for p in psutil.Process(pid or os.getpid()).children(recursive=True) if psutil else []:
        try:
            line = f"{p.pid} (started by {p.ppid()}) {p.status()} {_waits_in(p.pid)}: {' '.join(p.cmdline())[:300]}"
        except psutil.Error:                          # ended this instant
            continue
        out.append(line)
    return out


def _waits_in(pid):
    try:
        with open(f"/proc/{pid}/wchan", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:                                   # not Linux, or gone
        return ""


def _kill(nodeid, idle, out=None, leave=os._exit):
    out = out or REAL_STDERR
    out.write(f"\n+++++++++++++++++++ Timeout +++++++++++++++++++\n"
                     f"Timeout: {nodeid} showed no progress (no CPU time used) for {idle:.0f}s: stalled, stacks follow\n")
    out.flush()
    faulthandler.dump_traceback(file=out, all_threads=True)
    out.write("".join(f"still waiting for program {line}\n" for line in programs()))
    out.flush()
    leave(70)


def _over_limit(nodeid, seconds, out=None, programs_of=programs):
    """G19.158: one test passed its own wall limit. Name it in one line and end the programs it started (a test that
    waits for a keyboard waits on one); the test then fails by itself and the other tests of the shard still run."""
    out = out or REAL_STDERR
    out.write(f"TEST-LIMIT: {nodeid} ran {seconds:.0f}s, over its limit: its programs are ended\n")
    for line in programs_of():
        out.write(f"TEST-LIMIT: waiting program {line}\n")
    out.flush()
    if psutil:
        for child in psutil.Process().children(recursive=True):
            try:
                child.kill()
            except psutil.Error:
                pass


class Watchdog:
    """Testable core: `tick()` is one sample. `clock`, `cpu`, `kill` and `own` are injected by the tests.
    `own` is the CPU of the thread that ticks: reading the process tree costs CPU itself, and on Windows a dozen reads
    passed CPU_EPSILON, so a sleeping test counted as working (2026-12-22: a shard slept for an hour)."""

    def __init__(self, idle, clock=time.monotonic, cpu=cpu_seconds, kill=_kill, own=time.thread_time, limit=0,
                 over=None):
        self.idle, self.clock, self.cpu, self.kill, self.own = float(idle), clock, cpu, kill, own
        self.limit, self.over, self._began, self._over_node = float(limit), over or _over_limit, None, None
        self._mine = 0.0
        self.node = None
        self._cpu = None
        self._since = None

    def start_test(self, node):
        self.node, self._cpu, self._since = node, self.cpu() - self._mine, self.clock()
        self._began, self._over_node = self._since, None

    def end_test(self):
        self.node = None

    def tick(self):
        if self.node is None:
            return False
        began = self.own()
        now, used = self.clock(), self.cpu() - self._mine
        self._mine += self.own() - began             # our own reading is never the test's progress
        # abs: the total covers living children only, so it falls when one ends. A test that runs many short programs
        # never passed its first peak again and was killed while working (PR 2259: every fk name run in turn).
        if self.limit and now - self._began >= self.limit and self._over_node != self.node:
            self._over_node = self.node           # once per test: its programs end, the test fails, the shard goes on
            self.over(self.node, now - self._began)
        if abs(used - self._cpu) > CPU_EPSILON:
            self._cpu, self._since = used, now
            return False
        if now - self._since >= self.idle:
            self.kill(self.node, now - self._since)
            return True
        return False


_dog = None


def pytest_addoption(parser):
    parser.addoption("--stall-max", type=float, default=float(os.environ.get("FIELDKIT_STALL_MAX", 0)),
                     help="end the programs of a test that runs longer than this many seconds (0 = off)")
    parser.addoption("--stall-idle", type=float, default=float(os.environ.get("FIELDKIT_STALL_IDLE", 0)),
                     help="kill a test that uses no CPU for this many seconds (0 = off)")


def pytest_configure(config):
    global _dog
    idle = config.getoption("--stall-idle")
    if not idle or _dog is not None:
        return
    _dog = Watchdog(idle, limit=config.getoption("--stall-max"))
    poll = float(os.environ.get("FIELDKIT_STALL_POLL") or max(1.0, min(5.0, idle / 4)))

    def loop():
        while True:
            time.sleep(poll)
            _dog.tick()

    threading.Thread(target=loop, name="fieldkit-stall-watchdog", daemon=True).start()


def pytest_runtest_logstart(nodeid, location):
    if _dog:
        _dog.start_test(nodeid)


def pytest_runtest_logfinish(nodeid, location):
    if _dog:
        _dog.end_test()
