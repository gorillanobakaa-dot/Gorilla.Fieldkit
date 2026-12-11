"""Heat emergency 2026-12-11: a `dispatch tick` hung for 403 minutes although the dispatcher was meant to be off."""
import subprocess
import sys
import time

import pytest

from fieldkit import proc
from fieldkit.method import dispatch as d


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DISPATCH_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("FIELDKIT_DISPATCH_OFF", raising=False)
    yield
    proc.set_deadline(None)


def test_a_tick_has_a_two_minute_wall_clock_by_default():
    assert d.wall_s() == 120.0


def test_nothing_starts_a_tick_while_the_dispatcher_is_off(monkeypatch):
    monkeypatch.setattr(d, "live", lambda slug, pol=None: False)
    started = []
    monkeypatch.setattr(proc, "Popen", lambda *a, **k: started.append(a) or pytest.fail("a tick was started"))
    r = d.start_detached(".", slug="o/r")
    assert r.get("skipped") and r.get("off") and not started


def test_a_live_dispatcher_still_starts_its_tick(monkeypatch):
    monkeypatch.setattr(d, "live", lambda slug, pol=None: True)
    got = []
    r = d.start_detached(".", slug="o/r", spawn=lambda argv: got.append(argv) or 4242)
    assert r["pid"] == 4242 and got and got[0][-4:-2] == ["dispatch", "tick"]


def test_a_tick_past_twice_its_wall_clock_is_stopped_by_pid_and_its_lock_freed():
    now = time.time()
    lock = d.home("o/r") / "tick.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("{}", encoding="utf-8")
    killed = []
    out = d.sweep_overdue("o/r", now=now, wall=120, kill=killed.append, procs=[(11, now - 403 * 60), (12, now - 100), (13, now - 239)])
    assert out == [11] and killed == [11] and not lock.exists()
    assert "tick-orphan-stopped" in (d.home("o/r") / "journal.jsonl").read_text(encoding="utf-8")


def test_nothing_is_stopped_when_no_tick_is_overdue():
    now = time.time()
    assert d.sweep_overdue("o/r", now=now, wall=120, kill=lambda p: pytest.fail("killed"), procs=[(5, now - 30)]) == []


def test_tick_processes_finds_a_real_tick_by_its_command_line_only():
    tick = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "-m", "fieldkit", "dispatch", "tick"])
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "fieldkit", "dispatch", "status"])
    try:
        time.sleep(1)
        pids = [p for p, _ in d.tick_processes()]
        assert tick.pid in pids and other.pid not in pids
    finally:
        tick.kill()
        other.kill()


def test_the_backstop_ends_a_tick_whose_clean_stop_hangs(monkeypatch):
    died = []
    monkeypatch.setattr(d, "HARD_AFTER_S", 0.3)
    monkeypatch.setattr(d, "journal", lambda *a, **k: time.sleep(30))          # the clean stop blocks here
    dog = d.arm_watchdog("o/r", 0.2, die=died.append)
    for _ in range(100):
        if died:
            break
        time.sleep(0.1)
    dog.cancel()
    assert died == [3]
