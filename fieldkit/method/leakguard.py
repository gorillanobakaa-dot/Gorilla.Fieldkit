"""Leak guard: what a test leaves behind is found by the test that left it, not by the next innocent one.

Why (owner order 2026-12-12): a timer, a child process, an environment variable, the folder or a signal handler left
alive by one test breaks a LATER test in the same xdist worker, so the red looks random (git exit 15, `-9`, empty child
output, "worker crashed"). `snapshot()` before a test and `leaks(before)` after it name each leftover in one plain line.
Same on Windows and Linux; a snapshot is a few short lists.
"""
from __future__ import annotations

import os
import re
import signal
import sys
import threading
import time

# Set by pytest itself while a test runs; never the test's own doing.
_RUNNER_ENV = {"PYTEST_CURRENT_TEST"}
# multiprocessing starts these once, on first use (a ProcessPoolExecutor, compileall -j), and keeps them until the
# interpreter exits; the first test in a worker that touches multiprocessing would else be blamed for it.
_HELPER = re.compile(r"multiprocessing\.(resource_tracker|forkserver)")
# Modules whose module-level tables a test must put back (G19.159 part 3, 2026-12-25: a test left values in
# fieldkit.hog.registry._PARTS; it passed alone and failed in CI's order). Add a module here when a test breaks another so.
STATE_HOLDERS = ("fieldkit.hog.registry",)
_SIGNALS = [n for n in ("SIGINT", "SIGTERM", "SIGBREAK", "SIGHUP", "SIGUSR1", "SIGALRM") if hasattr(signal, n)]


def _console_holder() -> int | None:
    """The pid of fieldkit.proc's hidden console: made once per process, on purpose, and kept until it exits."""
    holder = getattr(sys.modules.get("fieldkit.proc"), "_holder", None)
    return getattr(holder, "pid", None)


def _children():
    try:
        import psutil
        out = {}
        holder = _console_holder()
        mine = set()                          # the holder and what Windows starts under it (its conhost.exe)
        if holder:
            try:
                h = psutil.Process(holder)
                mine = {holder} | {k.pid for k in h.children(recursive=True)}
            except psutil.Error:
                mine = {holder}
        for c in psutil.Process().children(recursive=True):
            try:
                cmd = " ".join(c.cmdline())
                if _HELPER.search(cmd):
                    continue                  # Python's own helper, one per process for its whole life: never a test's doing
                if c.pid in mine:
                    # the first test in a worker with no console that starts a program made it; the red then moved
                    # from test to test on main (test_ghpr, test_pycache, 2026-12-21). Only this pid: any other
                    # `cmd /c pause` a test leaves is still a leak.
                    continue
                if c.status() != psutil.STATUS_ZOMBIE:
                    out[c.pid] = (c.create_time(), cmd[:80])
            except psutil.Error:
                pass
        return out
    except Exception:
        return {}


def _handlers():
    if threading.current_thread() is not threading.main_thread():
        return {}
    out = {}
    for n in _SIGNALS:
        try:
            out[n] = signal.getsignal(getattr(signal, n))
        except (ValueError, OSError):
            pass
    return out


def _tables():
    """{module.NAME: a copy} of each module-level list, dict or set of the STATE_HOLDERS already imported."""
    out = {}
    for mod in STATE_HOLDERS:
        m = sys.modules.get(mod)
        for name, v in list(vars(m).items()) if m else []:
            if isinstance(v, (list, dict, set)):
                out[f"{mod}.{name}"] = (v, type(v)(v) if not isinstance(v, dict) else dict(v))   # the object and its content now
    return out


def snapshot():
    return {
        "tables": _tables(),
        "threads": set(threading.enumerate()),
        "children": _children(),
        "env": {k: v for k, v in os.environ.items() if k not in _RUNNER_ENV},
        "cwd": os.getcwd(),
        "signals": _handlers(),
    }


def leaks(before, grace_s=1.0):
    """-> list of plain lines, one per leftover. A thread or child that is just ending gets `grace_s` to finish."""
    lines = []
    deadline = time.monotonic() + grace_s
    while True:
        threads = [t for t in threading.enumerate() if t not in before["threads"] and t.is_alive()]
        kids = {p: v for p, v in _children().items() if before["children"].get(p, (None,))[0] != v[0]}
        if (not threads and not kids) or time.monotonic() >= deadline:
            break
        time.sleep(0.05)
    for t in threads:
        what = "timer" if isinstance(t, threading.Timer) else "thread"
        lines.append(f"left a {what} running: {t.name} ({getattr(t, '_target', None) or getattr(t, 'function', None)})")
    for pid, (_, cmd) in kids.items():
        lines.append(f"left a child process running: pid {pid} {cmd}")
    env = {k: v for k, v in os.environ.items() if k not in _RUNNER_ENV}
    for k in sorted(set(env) | set(before["env"])):
        if k not in before["env"]:
            lines.append(f"added environment variable {k} (use monkeypatch.setenv)")
        elif k not in env:
            lines.append(f"removed environment variable {k} (use monkeypatch.delenv)")
        elif env[k] != before["env"][k]:
            lines.append(f"changed environment variable {k} (use monkeypatch.setenv)")
    lines += _tables_left(before)
    if os.getcwd() != before["cwd"]:
        lines.append(f"changed the current folder to {os.getcwd()} (use monkeypatch.chdir)")
    now = _handlers()
    for n, h in now.items():
        if n in before["signals"] and before["signals"][n] != h:
            lines.append(f"changed the {n} handler (restore it)")
    return lines


def _tables_left(before):
    """-> one line per STATE_HOLDERS table the test left changed: its content, or the module's attribute rebound to another object."""
    out = []
    for n, (live, copy) in before.get("tables", {}).items():
        mod, _, attr = n.rpartition(".")
        now = getattr(sys.modules.get(mod), attr, live)
        if live != copy or now is not live:
            out.append(f"left {n} changed (put it back, or patch it with monkeypatch.setattr)")
    return out


def report(test, lines):
    return f"LEAK: {test} " + "; ".join(lines) + ". The next test in this worker pays for it; fix the leak, a rerun is not a fix."
