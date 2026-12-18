"""The one place fieldkit starts a child process (rules/CORE.md, owner order 2026-11-22).

On Windows a console program started by a process that has no console gets a new one, and Windows Terminal shows it as
a window. A child started detached has none, so every tool IT starts opens one: 410 windows on 2026-12-07. So there is
one console for a process and everything below it: children get no creation flag and inherit it; a process that has
none (a hook, a watcher, a scheduled task) makes one hidden console once and shares it. On Linux and macOS every
function is the plain `subprocess` call.

The enforcing test is `tests/test_no_console_spawn.py`: a raw `subprocess.run/Popen/...` outside this module fails CI
unless `fieldkit/proc_allow.yaml` lists it with a reason. Audit the live machine with `fieldkit hog consoles`.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

from fieldkit.core import nowindow

DETACHED_PROCESS = 0x00000008
CREATE_NEW_CONSOLE = 0x00000010
CREATE_NO_WINDOW = 0x08000000
# A program that outlives us and starts others: one hidden console of its own, which everything below it shares.
# Never DETACHED_PROCESS for it: with no console, the python.exe of a virtual environment opens a window (2026-12-08).
BACKGROUND = CREATE_NO_WINDOW | 0x00000200  # CREATE_NEW_PROCESS_GROUP
_holder = None
_holder_lock = threading.Lock()


def _shared_console() -> bool:
    """True when this process has a console that children inherit; makes one hidden console once when it has none."""
    global _holder
    try:
        import ctypes
        kernel = ctypes.windll.kernel32
        if not kernel.GetConsoleCP():
            with _holder_lock:
                if not kernel.GetConsoleCP():
                    if _holder is None or _holder.poll() is not None:
                        # ends by itself when this process does: its input closes
                        _holder = subprocess.Popen(["cmd.exe", "/d", "/q", "/c", "pause"], stdin=subprocess.PIPE,
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                   creationflags=CREATE_NO_WINDOW)
                    for _ in range(400):
                        if kernel.AttachConsole(_holder.pid):
                            break
                        time.sleep(0.005)
        if not kernel.GetConsoleCP():
            return False
    except (AttributeError, OSError, ValueError):  # no Windows API here (a test that fakes win32)
        return False
    nowindow.shared = True
    return True


def _same(stream, ours) -> bool:
    """`stream` writes where our own one does."""
    if stream is None or ours is None:
        return False
    try:
        return stream is ours or stream.fileno() == ours.fileno()
    except (AttributeError, OSError, ValueError):
        return False


def _prepare(kw: dict, args=()) -> dict:
    """kw for a child that shares our console (Windows); unchanged elsewhere."""
    if sys.platform != "win32":
        return kw
    flags = kw.get("creationflags", 0) or 0
    if flags & (CREATE_NEW_CONSOLE | DETACHED_PROCESS) or flags & BACKGROUND == BACKGROUND:
        # a daemon or a person's window: it must outlive us, so it leaves our kill-on-close job (core/lowprio.py)
        from fieldkit.core import lowprio
        if lowprio.active():
            kw = {**kw, "creationflags": flags | lowprio.CREATE_BREAKAWAY_FROM_JOB}
        return kw
    shared = _shared_console()
    out, err = kw.get("stdout"), kw.get("stderr")
    captured = kw.get("capture_output") or (out is not None and err is not None)
    # Our own streams, handed on while a person's console is open (`fk inbox`, `fieldkit find`): leave them alone.
    own = _same(out, sys.__stdout__) and _same(err, sys.__stderr__) and _has_console()
    kw = dict(kw)
    if not shared:
        kw["creationflags"] = flags | CREATE_NO_WINDOW
    if captured and not own and kw.get("stdin") is None and "input" not in kw:
        kw["stdin"] = subprocess.DEVNULL
    return kw


def _text(kw: dict) -> dict:
    """Text mode decodes as UTF-8 with replacement unless the caller chose an encoding. Without it Python uses the
    locale code page (cp1252 on Windows), which has no byte 0x81: a git diff or log holding one killed `ship push`
    in subprocess's reader thread with UnicodeDecodeError 'charmap' (2026-11-23). Children here speak UTF-8."""
    if (kw.get("text") or kw.get("universal_newlines")) and kw.get("encoding") is None:
        kw = {**kw, "encoding": "utf-8"}
        kw.setdefault("errors", "replace")
    return kw


_deadline = None


def set_deadline(at):
    """A program with a wall clock (the dispatcher's tick) gives every `run`, `check_output`, `check_call` and `call`
    the time that is left as its timeout, so no child can outlive it. `at` is a time.monotonic() value; None ends it."""
    global _deadline
    _deadline = at


def _bounded(kw: dict) -> dict:
    if _deadline is None:
        return kw
    left = max(1.0, _deadline - time.monotonic())
    return {**kw, "timeout": min(left, kw.get("timeout") or left)}


def _paced(a) -> None:
    """Every `gh` child waits on the one machine-wide GitHub pace first (fieldkit.ghpace, P59)."""
    try:
        from fieldkit import ghpace
        argv = a[0] if a else None
        if ghpace.is_gh(argv):
            ghpace.wait_hold()
            ghpace.wait(ghpace.kind(argv[1:]))
    except Exception:
        pass


def _shimmed(a, kw: dict) -> dict:
    """P59: a Fieldkit child that is NOT gh (an agent's shell, a job) gets the paced `gh` shim first on PATH; a gh child is
    marked as already paced, so the shim passes it straight through. The owner's own terminal is never touched."""
    try:
        from fieldkit import ghpace
        if ghpace.is_gh(a[0] if a else None):
            return {**kw, "env": {**(kw.get("env") if kw.get("env") is not None else os.environ), "FIELDKIT_GH_PACED": "1"}}
        if ghpace.shim_dir().exists():
            return {**kw, "env": ghpace.with_shim(kw.get("env"))}
    except Exception:
        pass
    return kw


def run(*a, **kw):
    if kw.pop("nopace", False):                   # the caller (fieldkit.ghpace) has paced this call itself
        return subprocess.run(*a, **_bounded(_prepare(_text(kw), a)))
    kw = _shimmed(a, kw)
    argv = a[0] if a else None
    try:
        from fieldkit import ghpace
        gh = ghpace.is_gh(argv)
    except Exception:
        gh = False
    if not gh:
        return subprocess.run(*a, **_bounded(_prepare(_text(kw), a)))
    what = ghpace.kind(argv[1:])                  # P59 step 2: hold, pace, then a slot kept for the WHOLE call
    ghpace.wait_hold()
    with ghpace.slot(what):
        ghpace.wait(what)
        r = subprocess.run(*a, **_bounded(_prepare(_text(kw), a)))
    try:
        err = (r.stderr if isinstance(r.stderr, str) else "") or ""
        if r.returncode and ghpace.REFUSED.search(err):
            ghpace.note_refusal(429 if "429" in err else 403, err, caller="proc")
    except Exception:
        pass
    return r


def _screenless(kw: dict) -> dict:
    """A detached or null-output child has no screen: the pager is off for it by environment, whatever it detects."""
    nul = subprocess.DEVNULL
    detached = (kw.get("creationflags", 0) or 0) & (CREATE_NEW_CONSOLE | DETACHED_PROCESS) \
        or kw.get("start_new_session") or (kw.get("stdout") == nul and kw.get("stdin") in (None, nul))
    if not detached or (kw.get("creationflags", 0) or 0) & CREATE_NEW_CONSOLE:
        return kw
    return {**kw, "env": {**(kw.get("env") if kw.get("env") is not None else os.environ), "FIELDKIT_BUDGET": "off"}}


def Popen(*a, **kw):  # noqa: N802 - mirrors subprocess.Popen
    _paced(a)
    kw = _shimmed(a, kw)
    return subprocess.Popen(*a, **_prepare(_text(_screenless(kw)), a))


def check_output(*a, **kw):
    _paced(a)
    kw = _shimmed(a, kw)
    kw.pop("stdout", None)
    if sys.platform == "win32" and kw.get("stderr") is None and not _has_console():
        kw["stderr"] = subprocess.DEVNULL  # nobody can read an inherited stderr here anyway
    return subprocess.run(*a, **_bounded(_prepare(_text({**kw, "stdout": subprocess.PIPE}), a)), check=True).stdout


def _has_console() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.GetConsoleWindow())
    except Exception:
        return True


def check_call(*a, **kw):
    _paced(a)
    return subprocess.check_call(*a, **_bounded(_prepare(kw, a)))


def call(*a, **kw):
    _paced(a)
    return subprocess.call(*a, **_bounded(_prepare(kw, a)))


def kill_tree(pid) -> int:
    """Stop exactly this process and its children, by PID (never by name): taskkill /T /F on Windows, psutil
    elsewhere. -> 0 when the signal was sent (or the process was already gone)."""
    if sys.platform == "win32":
        return run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True).returncode
    import psutil
    try:
        root = psutil.Process(int(pid))
        procs = root.children(recursive=True) + [root]
    except psutil.Error:
        return 0
    for p in procs:
        try:
            p.kill()
        except psutil.Error:
            pass
    return 0
