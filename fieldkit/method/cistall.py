# Version: 1.0.0 · updated 26-12-13-02-00
"""CI stall watchdog: a test is killed only when it shows NO PROGRESS, never because it is slow (plan row W3).

A pytest plugin (`-p fieldkit.method.cistall`). It replaces the old fixed per-test limit (pytest-timeout), which killed
a slow test that was still working and turned it into a false red.

Progress = the test process (and its child processes) used CPU time, or the test changed. A test that sleeps or is
deadlocked uses none: after `idle` seconds the watchdog dumps every thread's stack (faulthandler), prints a
`+++++ Timeout +++++` line (the marker `cihang.hung_node` reads) and ends the process, so the shard is re-run once.
A slow test that keeps computing runs on, up to the job's own timeout-minutes. A time limit only lets the WAITER give up
(rules/CORE.md LONG HORIZON); the idle watch never fails work that is progressing.

One test also has a wall limit (`--stall-max`, G19.158). Over it the test is named (`TEST-LIMIT`), its programs are ended,
and it fails: by its report when it returns, else its worker is ended after GRACE seconds and xdist starts a new one.

Config: env FIELDKIT_STALL_IDLE (seconds), FIELDKIT_STALL_POLL (sample interval), FIELDKIT_STALL_GRACE.
"""
import faulthandler
import os
import sys
import threading
import time

import pytest

try:
    import psutil
except ImportError:                                   # pragma: no cover - psutil is a declared dependency
    psutil = None

def real_stderr(stream=None, name=os.name):
    """-> a stream of this program's own that reaches the job log. -p plugins are imported before pytest captures, so a
    copy taken now is the real one. The dump written to the captured stderr was lost with os._exit, so a stalled worker
    showed only "node down" (main, 2026-12-23). On Windows an xdist worker has fd 2 pointed at NUL by execnet
    (gateway_base.init_popen_io), which keeps the real stream as sys.stderr: there the copy is taken of that stream,
    else the TEST-LIMIT line and the stacks of a Windows worker went nowhere (PR 3342, run 51857043536)."""
    fd = 2
    if name == "nt":
        try:
            fd = (stream or sys.stderr).fileno()
        except (AttributeError, OSError, ValueError):
            fd = 2
    try:
        return os.fdopen(os.dup(fd), "w", encoding="utf-8", errors="replace")
    except OSError:                                   # pragma: no cover - no stderr at all
        return sys.stderr


REAL_STDERR = real_stderr()

CPU_EPSILON = 0.05                                    # seconds of CPU per sample that count as "working"
GRACE = 30.0                                          # seconds a test over its limit gets to return by itself
WINDOW_GUARD = "fieldkit-window-guard"                # the thread of hog/flash.py Guard: the suite's work, not a test's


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


def guard_seconds():
    """-> CPU seconds of the window guard the suite runs in each Windows worker. It looks every 0.05 s and used 0.17 s of
    CPU in 15 s (2026-12-25), so a test that waited at a keyboard counted as working for 89 minutes."""
    ids = {t.native_id for t in threading.enumerate() if t.name == WINDOW_GUARD}
    if not ids or psutil is None:
        return 0.0
    try:
        return sum(t.user_time + t.system_time for t in psutil.Process().threads() if t.id in ids)
    except psutil.Error:
        return 0.0


def work_seconds():
    return cpu_seconds() - guard_seconds()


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
    """G19.158: one test passed its own wall limit. Name it in one line and end the programs it started. A test that
    waited for one of them now returns, and `pytest_runtest_makereport` fails it; `_end_worker` is for one that does not.
    This process's own conhost.exe stays: it is the console the next tests of this worker need."""
    out = out or REAL_STDERR
    out.write(f"{limit_line(nodeid, seconds)}: its programs are ended\n")
    for line in programs_of():
        out.write(f"TEST-LIMIT: waiting program {line}\n")
    out.flush()
    if psutil:
        for child in psutil.Process().children(recursive=True):
            try:
                if child.name().lower() == "conhost.exe" and child.ppid() == os.getpid():
                    continue
                child.kill()
            except psutil.Error:
                pass


def limit_line(nodeid, seconds):
    return f"TEST-LIMIT: {nodeid} ran {seconds:.0f}s, over its limit"


def _end_worker(nodeid, seconds, out=None, leave=os._exit):
    """The test over its limit waits inside its own process (a keyboard, a lock): only the end of the process ends it.
    xdist reports that test as failed and starts a new worker for the others. No `Timeout` marker: a re-run of the
    whole shard would wait for the same answer again."""
    out = out or REAL_STDERR
    out.write(f"{limit_line(nodeid, seconds)}, and still runs: its worker is ended, stacks follow\n")
    out.flush()
    faulthandler.dump_traceback(file=out, all_threads=True)
    out.flush()
    leave(70)


class Watchdog:
    """Testable core: `tick()` is one sample. `clock`, `cpu`, `kill` and `own` are injected by the tests.
    `own` is the CPU of the thread that ticks: reading the process tree costs CPU itself, and on Windows a dozen reads
    passed CPU_EPSILON, so a sleeping test counted as working (2026-12-22: a shard slept for an hour)."""

    def __init__(self, idle, clock=time.monotonic, cpu=cpu_seconds, kill=_kill, own=time.thread_time, limit=0,
                 over=_over_limit, end=_end_worker, grace=GRACE):
        self.idle, self.clock, self.cpu, self.kill, self.own = float(idle), clock, cpu, kill, own
        self.limit, self.over, self.end, self.grace = float(limit), over, end, float(grace)
        self._began, self._over_at = None, None
        self._mine = 0.0
        self.node = None
        self._cpu = None
        self._since = None

    def start_test(self, node):
        self._cpu, self._since = self.cpu() - self._mine, self.clock()
        self._began, self._over_at = self._since, None
        self.node = node                             # last: a tick in between would judge it by the clock of the test before

    def end_test(self):
        self.node = None

    def overran(self, node):
        """-> the seconds `node` has run when that is over the wall limit, else 0."""
        ran = self.clock() - self._began if self.limit and node is not None and node == self.node else 0
        return ran if ran >= self.limit else 0

    def tick(self):
        node = self.node
        if node is None:
            return False
        ran = self.overran(node)
        if ran and self._over_at is None:            # once per test
            self._over_at = self.clock()
            self.over(node, ran)
        elif ran and self.clock() - self._over_at >= self.grace:
            self.end(node, ran)
            return True
        began = self.own()
        now, used = self.clock(), self.cpu() - self._mine
        self._mine += self.own() - began             # our own reading is never the test's progress
        # abs: the total covers living children only, so it falls when one ends. A test that runs many short programs
        # never passed its first peak again and was killed while working (PR 2259: every fk name run in turn).
        if abs(used - self._cpu) > CPU_EPSILON:
            self._cpu, self._since = used, now
            return False
        if now - self._since >= self.idle:
            self.kill(self.node, now - self._since)
            return True
        return False


def watch(dog, poll, sleep=time.sleep, rounds=None, out=None):
    """The watch thread. One failed sample (a process read that raised something psutil does not name) used to end this
    thread for good: no TEST-LIMIT, no stacks, and a hung Windows test held its shard for 36 minutes (G19.218). A failed
    sample is now said once per kind of error and the next one follows."""
    said = set()
    while rounds is None or rounds > 0:
        sleep(poll)
        rounds = rounds - 1 if rounds is not None else None
        try:
            dog.tick()
        except Exception as e:                        # the watch itself must outlive any one failed read
            if type(e).__name__ not in said:
                said.add(type(e).__name__)
                (out or REAL_STDERR).write(f"TEST-LIMIT: the stall watch failed one sample ({e!r}); it goes on\n")
                (out or REAL_STDERR).flush()


_dog = None


def pytest_addoption(parser):
    parser.addoption("--stall-max", type=float, default=float(os.environ.get("FIELDKIT_STALL_MAX", 0)),
                     help="fail a test that runs longer than this many seconds, and end its worker when it does not return (0 = off)")
    parser.addoption("--stall-idle", type=float, default=float(os.environ.get("FIELDKIT_STALL_IDLE", 0)),
                     help="kill a test that uses no CPU for this many seconds (0 = off)")


def is_controller(config):
    """True in the xdist process that only hands out tests. Its children are the workers: the wall limit of one test,
    armed here, would end them all."""
    return not hasattr(config, "workerinput") and bool(config.getoption("numprocesses", None)
                                                       or config.getoption("tx", None))


def pytest_configure(config):
    global _dog
    idle = config.getoption("--stall-idle")
    if not idle or _dog is not None:
        return
    _dog = Watchdog(idle, cpu=work_seconds, limit=0 if is_controller(config) else config.getoption("--stall-max"),
                    grace=float(os.environ.get("FIELDKIT_STALL_GRACE") or GRACE))
    poll = float(os.environ.get("FIELDKIT_STALL_POLL") or max(1.0, min(5.0, idle / 4)))

    def loop():
        watch(_dog, poll)

    threading.Thread(target=loop, name="fieldkit-stall-watchdog", daemon=True).start()


def pytest_runtest_logstart(nodeid, location):
    if _dog:
        _dog.start_test(nodeid)


def pytest_runtest_logfinish(nodeid, location):
    if _dog:
        _dog.end_test()


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item, call):
    """A test that returned after its limit has failed, whatever it says itself: its programs were ended under it."""
    report = yield
    ran = _dog.overran(item.nodeid) if _dog else 0
    if ran and report.outcome != "failed":
        report.outcome, report.longrepr = "failed", limit_line(item.nodeid, ran)
        if hasattr(report, "wasxfail"):
            del report.wasxfail
    return report
