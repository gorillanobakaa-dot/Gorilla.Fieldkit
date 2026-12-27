"""G19.189: the proof runner stops what a test started, at its bound and after its end.

From 2026-12-24 to 26 the nightly proofs run lost one CI machine a day: a swap that broke a stop rule left a program that
spins for ever, the runner stopped only the test, and the spinners took the machine's processors."""
import sys
import time

import psutil

from fieldkit.method import mutate as mu


def _test_that_starts_a_spinner(note, then):
    """A 'test' that starts a program that never ends, writes its number down, and then does `then`."""
    return [sys.executable, "-c",
            "import subprocess, sys, time\n"
            "p = subprocess.Popen([sys.executable, '-c', 'while True: pass'])\n"
            f"open({str(note)!r}, 'w').write(str(p.pid))\n"
            f"{then}\n"]


def _gone(pid, within=15):
    end = time.monotonic() + within
    while time.monotonic() < end:
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                return True
        except psutil.Error:
            return True
        time.sleep(0.1)
    return False


def _never_left_behind(pid):
    try:
        psutil.Process(pid).kill()                      # a red test leaves no spinner on the machine either
    except psutil.Error:
        pass


def test_a_test_stopped_at_its_bound_takes_its_programs_with_it(tmp_path, monkeypatch):
    monkeypatch.setattr(mu, "TICK_S", 0.2)
    note = tmp_path / "pid"
    passed, out = mu.run_test(_test_that_starts_a_spinner(note, "time.sleep(120)"), timeout=15)      # room for a slow machine to start the spinner
    pid = int(note.read_text())
    try:
        assert passed is None and "never ends (stopped after 15 s)" in out
        assert _gone(pid)
    finally:
        _never_left_behind(pid)


def test_what_a_finished_test_left_running_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(mu, "TICK_S", 0.2)
    note = tmp_path / "pid"
    passed, _out = mu.run_test(_test_that_starts_a_spinner(note, "time.sleep(2); sys.exit(1)"), timeout=20)
    pid = int(note.read_text())
    try:
        assert passed is False                          # it ended and failed: a verdict, not "never ends"
        assert _gone(pid)
    finally:
        _never_left_behind(pid)


def test_a_test_that_passes_still_passes_and_its_output_comes_back():
    assert mu.run_test([sys.executable, "-c", "print('1 passed')"], timeout=60) == (True, "1 passed\n")
    assert mu.run_test(["no-such-program-fieldkit"])[0] is None


def test_a_leftover_that_holds_no_output_open_is_stopped_when_the_test_ends_by_itself(tmp_path, monkeypatch):
    """The test ends and its pipes close at once, so only the last stop can end the spinner it was seen to start."""
    monkeypatch.setattr(mu, "TICK_S", 0.2)
    note = tmp_path / "pid"
    test = [sys.executable, "-c",
            "import subprocess, sys, time\n"
            "p = subprocess.Popen([sys.executable, '-c', 'while True: pass'], stdin=subprocess.DEVNULL,\n"
            "                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
            f"open({str(note)!r}, 'w').write(str(p.pid))\n"
            "time.sleep(2)\n"]                          # longer than a tick: the spinner is seen while the test runs
    passed, _out = mu.run_test(test, timeout=60)
    pid = int(note.read_text())
    try:
        assert passed is True
        assert _gone(pid)
    finally:
        _never_left_behind(pid)
