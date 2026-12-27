"""Stop guard: a test can stop only a program that started after the test run began.

Why (2026-12-27, G19.206): tests/test_contain_ppid_reuse.py gave liveness.stop_pid a made-up list of programs, but the
made-up list did not reach fieldkit.proc.tree, which read the real computer. With the line "never stop a protected
program" broken (the proofs audit breaks it on purpose, every night) the test asked for everything below program 1 and
stopped every program of the CI user, the GitHub runner included. One part of the audit lost its machine three nights
in a row and left no log. On a person's computer the same test would have closed everything they had open.

Like a demolition crew that may only knock down what it built this morning: an older wall is somebody's house.

`install()` (tests/conftest.py, once a run) stands in front of psutil's kill, terminate, send_signal and suspend and of
os.kill and os.killpg. A stop of an older program is refused with `StopRefused`, written down, and the test that asked
fails by name at its end (`take`, `report`). Asking whether a program is there (signal 0) always passes, and so does a
program that is already gone. The workers of one run share one beginning through the environment.

Limits: a program stopped through another program (taskkill, kill, pkill), or by a child program the test started, is
not seen. A process group is judged by its first program; a group whose first program is gone is let through.
"""
from __future__ import annotations

import os

ENV = "FIELDKIT_TEST_RUN_BORN"                  # when the run began: the creation time of its first process
STOPS = ("kill", "terminate", "send_signal", "suspend")
GONE = "gone"                                    # the program ended: nothing is left to protect
_real: dict = {}                                 # the functions the guard stands in front of
_refused: list = []                              # one line a refused stop, until the test's end takes them
_run: dict = {}                                  # when the run began, read once


class StopRefused(PermissionError):
    """A test asked to stop a program that is older than the test run."""


def born() -> float:
    """-> when this test run began. Read from the same clock as every program's own age, so no two clocks are compared."""
    if "born" not in _run:
        if ENV not in os.environ:
            import psutil
            os.environ[ENV] = repr((_real.get("Process") or psutil.Process)(os.getpid()).create_time())
        _run["born"] = float(os.environ[ENV])
    return _run["born"]


def allowed(pid, created, since) -> bool:
    """-> True when a test may stop this program: itself, or one that started after the run began. A program whose age
    cannot be read (another user's) is never allowed."""
    if int(pid) == os.getpid():
        return True
    return created is not None and created > since


def age_of(pid):
    """-> the creation time of a program, GONE when it ended, None when it cannot be read."""
    import psutil
    try:
        return (_real.get("Process") or psutil.Process)(int(pid)).create_time()
    except psutil.NoSuchProcess:
        return GONE
    except (psutil.Error, OSError, ValueError):
        return None


def judge(pid, created, how, since=None):
    """Let the stop through, or refuse it: write it down and raise StopRefused."""
    if created == GONE or allowed(pid, created, born() if since is None else since):
        return
    line = f"{how} of program {pid}"
    _refused.append(line)
    raise StopRefused(f"refused: {line}, which is older than this test run.\n"
                      "A test may stop only a program it started: give the test a made-up program, or start one in it.")


def target(pid):
    """-> the program that stands for what os.kill(pid) reaches: itself, or the first program of a group; None for
    'my whole group' (0) and 'everything' (-1), which no test may stop."""
    pid = int(pid)
    if pid > 0:
        return pid
    return -pid if pid < -1 else None


def _kill(pid, sig):
    if sig != 0:
        who = target(pid)
        judge(pid if who is None else who, None if who is None else age_of(who), "os.kill")
    return _real["os.kill"](pid, sig)


def _killpg(pgid, sig):
    if sig != 0:
        who = target(-abs(int(pgid)))
        judge(pgid if who is None else who, None if who is None else age_of(who), "os.killpg")
    return _real["os.killpg"](pgid, sig)


def guarded(name, real):
    """-> psutil's `name`, with the guard in front of it."""
    def stop(self, *args, **kw):
        if not (name == "send_signal" and args and args[0] == 0):
            judge(self.pid, age_of(self.pid), f"psutil {name}")
        return real(self, *args, **kw)
    stop.__name__ = name
    return stop


def install():
    """Stand in front of every stop this process can make. Twice is once. -> when the run began."""
    if _real:
        return born()
    import psutil
    _real["Process"] = psutil.Process
    for name in STOPS:
        _real[name] = getattr(psutil.Process, name)
        setattr(psutil.Process, name, guarded(name, _real[name]))
    _real["os.kill"], os.kill = os.kill, _kill
    if hasattr(os, "killpg"):
        _real["os.killpg"], os.killpg = os.killpg, _killpg
    return born()


def installed() -> bool:
    """-> True while the guard stands in front of os.kill and psutil's kill."""
    import psutil
    return os.kill is _kill and getattr(psutil.Process.kill, "__module__", "") == __name__


def take() -> list:
    """-> the stops refused since the last call, and forget them."""
    out = list(_refused)
    del _refused[:]
    return out


def report(nodeid, refused) -> str:
    """-> what the test's end says: what was refused first, then what to do."""
    return (f"{nodeid} tried to stop {len(refused)} program(s) that are older than the test run (refused, nothing was "
            "stopped):\n" + "\n".join("  " + x for x in refused[:10])
            + "\nGive the test a made-up program that reaches every reader, or start the program inside the test.")
