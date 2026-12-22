"""A job's PID after a restart belongs to another program (2026-12-22): the job is over, the other program is untouched."""
import os
import subprocess
import sys
import time

from fieldkit.lifecycle import jobpid, routing, tasks, taskstop


def _at(shift=0):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() + shift))


def _job(**kw):
    return {"id": "T1", "status": "started", "on": "here", "pid": os.getpid(), "at": _at(), "wall": 120, **kw}


def _other_birth():
    born = jobpid.birth(os.getpid())
    return {**born, "create_time": born["create_time"] - 5000}


def test_the_jobs_own_process_is_alive_and_holds_its_slot():
    t = _job(born=jobpid.birth(os.getpid()))
    assert jobpid.alive(t) and not jobpid.reused(t)
    assert routing.running({"T1": t}) == [t] and tasks.settle({"T1": t}) == []


def test_a_pid_another_program_has_now_frees_the_slot_and_ends_the_job():
    t = _job(born=_other_birth())
    assert not jobpid.alive(t) and routing.running({"T1": t}) == [] and not tasks.is_live(t, time.time(), None)
    assert tasks.settle({"T1": t}, merged=lambda *a: "") == ["T1"] and t["status"] == "died"


def test_an_old_record_without_a_birth_is_judged_by_when_the_process_started():
    now = time.time()
    late = lambda pid, how: now                                   # noqa: E731 - the process started now
    assert jobpid.reused(_job(at=_at(-7200)), late)                # the job started two hours before it
    assert not jobpid.reused(_job(at=_at(-60)), late)              # a slow start is still the job
    assert not jobpid.reused(_job(at=_at(-7200), resumed="auth"), late)


def test_what_cannot_be_measured_is_never_called_dead():
    unknown = lambda pid, how: None                                # noqa: E731
    assert not jobpid.reused(_job(born=_other_birth()), unknown)
    assert not jobpid.reused(_job(at=_at(-7200)), unknown) and not jobpid.reused({"pid": os.getpid()})


def test_stop_never_touches_the_program_that_has_the_old_pid():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
    try:
        born = jobpid.birth(p.pid)
        calls = []
        r = taskstop.stop({"pid": p.pid, "born": {**born, "create_time": born["create_time"] - 5000}}, grace=1,
                          run=lambda *a, **k: calls.append(a), kill=lambda *a: calls.append(a))
        assert calls == [] and r["signalled"] == [] and p.poll() is None
    finally:
        p.kill()
        p.wait()
