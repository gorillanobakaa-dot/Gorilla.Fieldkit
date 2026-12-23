"""G18.42: a command of the sweep that starts a program and ends must not leave the program running (`fk hub-start`)."""
import sys
import time

import pytest

psutil = pytest.importorskip("psutil")

from fieldkit.method import tester_path as tp

STARTER = ("import subprocess, sys; "
           "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); print(p.pid)")


def test_a_program_the_command_started_is_stopped_by_its_process_id(monkeypatch):
    monkeypatch.setattr(tp, "argv_for", lambda command: [sys.executable, "-c", STARTER])
    code, out = tp.run_fresh("fk hub-start", idle=30)
    pid = int(out.split()[-1])
    for _ in range(50):
        if not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
            break
        time.sleep(0.1)
    assert not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE, "left running"


def test_reap_leaves_a_program_without_the_mark_alone():
    import subprocess
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert other.pid not in tp.reap("no-such-mark")
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()
