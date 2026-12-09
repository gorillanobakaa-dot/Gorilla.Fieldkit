"""2026-12-09 (PR 967): on Windows time.monotonic() ticks in about 15.6 ms, so a quick command read 0.0 s and the
e2e-many check "every command took time" failed. Durations are measured with time.perf_counter()."""
import sys

from fieldkit.core import contain


def test_a_quick_command_still_takes_measurable_time():
    with contain.Container("seconds", deadline_s=60) as c:
        got = [c.run([sys.executable, "-S", "-c", "pass"]).seconds for _ in range(5)]
    assert all(s > 0 for s in got), got


def test_durations_use_the_fine_clock():
    src = open(contain.__file__, encoding="utf-8").read()
    assert "t0 = time.monotonic()" not in src and "time.monotonic() - t0" not in src
