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
