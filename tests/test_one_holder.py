"""A lock belongs to its holder, not to the clock, and a start without an answer is not tried twice (audit 2026-12-24)."""
import json
import os
import subprocess

import pytest

from fieldkit.agents import bridge, ssh
from fieldkit.buildh import task
from fieldkit.core import contain
from fieldkit.migrate import guard, plan
from fieldkit.peers import link


def no_answer(argv, **kw):
    raise subprocess.TimeoutExpired(argv, kw.get("timeout"))


def test_a_start_without_an_answer_says_it_may_have_started():
    with pytest.raises(RuntimeError, match="may have started"):
        ssh.start_once(no_answer, ["x"])


def test_no_answer_over_the_cable_starts_no_second_session(monkeypatch):
    second = []
    monkeypatch.setattr(bridge.fkproc, "run", no_answer)
    monkeypatch.setattr(bridge.ssh, "run_ssh_ask", lambda *a, **k: second.append(a))
    with pytest.raises(RuntimeError, match="may have started"):
        bridge.ask("agy", "say hello", where="other")
    assert not second


def test_an_old_send_lock_with_a_live_holder_is_not_taken(tmp_path):
    path = tmp_path / "seq.lock"
    with link._Lock(path):
        os.utime(f"{path}.oslock", (1, 1))
        with pytest.raises(TimeoutError), link._Lock(path, wait=0.1):
            pass
    with link._Lock(path, wait=0.1):
        pass


def test_a_reused_number_does_not_hold_the_writers_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(plan, "state_dir", lambda task_id: tmp_path)
    monkeypatch.setattr(guard, "_alive", lambda pid: True)
    monkeypatch.setattr(contain, "ctime", lambda pid: 500.0)
    lock = tmp_path / "writer.lock"
    rec = {"pid": 999999, "action": "build-run", "t": "x"}
    for held in ({**rec, "ct": 500.0}, rec):                 # the same start, or a lock from before starts were written
        lock.write_text(json.dumps(held), encoding="utf-8")
        with pytest.raises(task.Refused, match="one writer at a time"):
            guard.take_writer("t1", "install")
    lock.write_text(json.dumps({**rec, "ct": 100.0}), encoding="utf-8")
    guard.take_writer("t1", "install")
    assert json.loads(lock.read_text(encoding="utf-8"))["pid"] == os.getpid()
    guard.release_writer("t1")
