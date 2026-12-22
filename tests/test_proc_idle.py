"""fieldkit.proc.run_idle: a child is stopped only when it makes no progress, never on a wall clock (owner 2026-12-21)."""
import subprocess
import sys

import pytest

from fieldkit import proc

SLOW = [sys.executable, "-c", "import time; time.sleep(3); print('done')"]


class Clock:
    def __init__(self, step):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def test_a_slow_child_that_still_makes_progress_is_never_stopped():
    moving = iter(range(10 ** 6))
    r = proc.run_idle(SLOW, idle=1, clock=Clock(100), sample=lambda pid: next(moving), tick=0.2)
    assert r.returncode == 0 and r.stdout.strip() == "done"


def test_a_child_with_no_progress_is_stopped_after_the_idle_window():
    with pytest.raises(subprocess.TimeoutExpired) as e:
        proc.run_idle(SLOW, idle=5, clock=Clock(10), sample=lambda pid: 1.0, tick=0.2)
    assert e.value.output == "no progress"


def test_output_and_exit_code_come_back_as_text():
    r = proc.run_idle([sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(4)"])
    assert (r.returncode, r.stdout.strip(), r.stderr.strip()) == (4, "out", "err")


LIVE = [sys.executable, "-c", "import time\nprint('ready on port 1', flush=True)\nfor _ in range(300): time.sleep(0.05)"]


def test_a_program_that_stays_open_is_read_and_closed():
    moving = iter(range(10 ** 6))                         # it uses CPU for ever: never "no progress"
    r = proc.run_idle(LIVE, idle=300, clock=Clock(100), sample=lambda pid: next(moving), tick=0.5, screen=True)
    assert r.returncode is proc.STAYS_OPEN and r.stdout.strip() == "ready on port 1"


def test_a_watch_that_rewrites_its_status_line_is_closed():
    """2026-12-22: `fk build-harness-watch` rewrote its clock every 5 s and held a CI shard for 88 minutes, twice."""
    moving = iter(range(10 ** 6))
    code = ("import time\nprint('watching (Ctrl+C to stop)', flush=True)\n"
            "for i in range(600): print(f'\\r{i} steps ', end='', flush=True); time.sleep(0.1)")
    r = proc.run_idle([sys.executable, "-c", code], idle=300, clock=Clock(30), sample=lambda pid: next(moving), tick=0.3,
                      screen=True)
    assert r.returncode is proc.STAYS_OPEN and "watching" in r.stdout and "599 steps" not in r.stdout


def test_a_program_that_prints_on_and_on_is_closed_too():
    moving = iter(range(10 ** 6))
    r = proc.run_idle([sys.executable, "-c", "for _ in range(300000): print('x' * 1000, flush=True)"], idle=10 ** 9,
                      sample=lambda pid: next(moving), tick=0.2, screen=True)
    assert r.returncode is proc.STAYS_OPEN and len(r.stdout) >= proc.SCREEN_BYTES


def test_a_silent_worker_is_left_alone_and_named():
    moving, named = iter(range(10 ** 6)), []
    r = proc.run_idle(SLOW, idle=300, clock=Clock(100), sample=lambda pid: next(moving), tick=0.2, screen=True,
                      quiet=named.append)
    assert r.returncode == 0 and r.stdout.strip() == "done" and named and named[0] == SLOW
