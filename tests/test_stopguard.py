"""The stop guard (fieldkit/method/stopguard.py, put in place by tests/conftest.py): a test can stop only a program that
started after the test run began. 2026-12-27 (G19.206): a made-up program list missed one reader and a test stopped every
program of the CI user. Every stop in this file goes to a made-up function, so a broken guard stops nothing real."""
import os
import subprocess
import sys

import psutil
import pytest

from fieldkit.method import stopguard

OLDER = os.getppid()          # the program that started this test run: real, and older than the run
NOBODY = 5000001              # no real program can have this number


@pytest.fixture
def through(monkeypatch):
    """Made-up functions where the real stops stand. -> what the guard let through."""
    got = []
    monkeypatch.setitem(stopguard._real, "os.kill", lambda pid, sig: got.append(("os.kill", pid, sig)))
    monkeypatch.setitem(stopguard._real, "os.killpg", lambda pgid, sig: got.append(("os.killpg", pgid, sig)))
    yield got
    stopguard.take()          # what this file had refused on purpose is not this test's fault


@pytest.mark.parametrize("pid, created, since, may", [
    (NOBODY, 99.0, 100.0, False),          # older than the run
    (NOBODY, 100.0, 100.0, False),         # as old as the run: the run's own first process, or what started it
    (NOBODY, 100.5, 100.0, True),          # started after the run began
    (NOBODY, None, 100.0, False),          # its age cannot be read: another user's
    ("me", None, 100.0, True),             # the test process may always end itself
])
def test_only_a_program_younger_than_the_run_may_be_stopped(pid, created, since, may):
    pid = os.getpid() if pid == "me" else pid      # read here: a number in the test's name differs in every worker
    assert stopguard.allowed(pid, created, since) is may


def test_a_stop_of_an_older_program_is_refused_and_written_down(through):
    with pytest.raises(stopguard.StopRefused) as said:
        stopguard._kill(OLDER, 9)
    assert through == []
    assert stopguard.take() == [f"os.kill of program {OLDER}"]
    first, second = str(said.value).splitlines()
    assert first.startswith("refused: os.kill") and "made-up program" in second      # what, then what to do


def test_asking_whether_a_program_is_there_always_passes(through):
    stopguard._kill(OLDER, 0)
    assert through == [("os.kill", OLDER, 0)] and stopguard.take() == []


@pytest.mark.parametrize("everything", [0, -1])
def test_my_whole_group_and_everything_are_never_stopped(through, everything):
    with pytest.raises(stopguard.StopRefused):
        stopguard._kill(everything, 15)
    assert through == []


def test_a_group_is_judged_by_its_first_program(through, monkeypatch):
    assert [stopguard.target(x) for x in (7, -7, 0, -1)] == [7, 7, None, None]
    monkeypatch.setattr(stopguard, "age_of", lambda pid: 1.0)          # a made-up first program, far older than the run
    with pytest.raises(stopguard.StopRefused):
        stopguard._killpg(NOBODY, 15)
    with pytest.raises(stopguard.StopRefused):
        stopguard._killpg(1, 15)                                       # group 1 is the computer's first program
    assert through == [] and stopguard.take()[0] == f"os.killpg of program {NOBODY}"


def test_a_program_the_test_started_is_let_through():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        stopguard.judge(child.pid, stopguard.age_of(child.pid), "os.kill")      # no refusal
        assert stopguard.take() == []
    finally:
        child.kill()          # through the guard itself: the real stop of a program this test started
        child.wait(30)


def test_a_program_that_is_gone_is_nobodys():
    assert stopguard.age_of(NOBODY) == stopguard.GONE
    stopguard.judge(NOBODY, stopguard.GONE, "os.kill")
    assert stopguard.take() == []


def test_psutils_stops_have_the_guard_in_front(through):
    ended = []
    kill = stopguard.guarded("kill", lambda self: ended.append(self.pid))
    with pytest.raises(stopguard.StopRefused):
        kill(psutil.Process(OLDER))
    assert ended == [] and stopguard.take() == [f"psutil kill of program {OLDER}"]
    ask = stopguard.guarded("send_signal", lambda self, sig: ended.append((self.pid, sig)))
    ask(psutil.Process(OLDER), 0)
    assert ended == [(OLDER, 0)]


def test_the_guard_stands_in_this_test_run():
    assert stopguard.installed()
    assert stopguard.born() <= psutil.Process(os.getpid()).create_time()
    src = (__import__("pathlib").Path(__file__).parent / "conftest.py").read_text(encoding="utf-8")
    assert "_stopguard.install()" in src and "_stopguard.take()" in src and "_stopguard.report(" in src


def test_the_report_says_what_was_refused_then_what_to_do():
    text = stopguard.report("tests/test_x.py::test_y", ["os.kill of program 1"])
    lines = text.splitlines()
    assert lines[0].startswith("tests/test_x.py::test_y tried to stop 1 program(s)") and lines[1] == "  os.kill of program 1"
    assert "made-up program" in lines[-1]
