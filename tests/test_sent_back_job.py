"""A job whose `done` was refused and whose process still runs keeps its place (2026-12-22: a refused job was written as
failed, its place was given away and a second job started on the same pull request)."""
import os

import psutil
import pytest

from fieldkit.lifecycle import routing, tasks

ME = {"create_time": psutil.Process().create_time(), "how": "psutil"}
BAD = lambda *a, **k: {"kind": "send_back", "why": "its pull request is red"}      # noqa: E731


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(tasks, "_room", lambda *a: None)
    monkeypatch.setattr(tasks, "board", lambda *a: True)


def job(**kw):
    t = dict({"id": "T1", "status": "started", "on": "here", "pid": os.getpid(), "born": ME, "title": "x",
              "at": "2026-12-22 10:00:00", "accept": "true", "failures": 1}, **kw)
    tasks._append(t)
    return t


def test_a_refused_job_that_still_runs_keeps_its_place_and_the_worker_reads_the_refusal():
    job()
    said = tasks.report("T1", "done", note="all green", reviewer=BAD, fixer=BAD)
    assert said["status"] == "failed" and "its pull request is red" in said["note"]
    led = tasks.ledger()
    assert led["T1"]["status"] == "started" and led["T1"]["sent_back"] and led["T1"]["failures"] == 2
    assert [t["id"] for t in routing.running(led)] == ["T1"]


def test_a_failed_acceptance_command_keeps_the_place_too(monkeypatch):
    from fieldkit.lifecycle import acceptline
    monkeypatch.setattr(acceptline, "run", lambda *a, **k: (False, "exit 3"))
    job(failures=0)
    assert tasks.report("T1", "done", note="x")["accept_failed"]
    assert tasks.ledger()["T1"]["status"] == "started"


@pytest.mark.parametrize("gone", [{"pid": 2 ** 22 + 1}, {"born": dict(ME, create_time=1.0)}, {"born": None}, {"on": "peer"}])
def test_without_proof_that_its_own_process_runs_it_is_failed(gone):
    job(**gone)
    tasks.report("T1", "done", note="x", reviewer=BAD, fixer=BAD)
    assert tasks.ledger()["T1"]["status"] == "failed"


@pytest.mark.parametrize("wall", [0, 120, None])
def test_a_working_job_is_counted_however_long_it_runs(wall):
    """A clock gave its place away after 2 h 15 min; only the end of its process does."""
    month = {"T1": job(at="2026-11-22 10:00:00", wall=wall)}
    assert [t["id"] for t in routing.running(month)] == ["T1"]
    assert routing.running({"T1": job(at="2026-11-22 10:00:00", wall=wall, pid=2 ** 22 + 1)}) == []
    assert routing.running({"T1": job(at="2026-11-22 10:00:00", wall=0, on="peer")}) and not routing.running(
        {"T1": job(at="2026-11-22 10:00:00", wall=120, on="peer")})


def test_its_end_is_judged_again():
    led = {"T1": job(sent_back="2026-12-22 10:20:00", log="")}
    tasks.settle(led, alive=lambda pid: False, merged=lambda *a: "", gate_fn=BAD)
    assert led["T1"]["status"] in ("died", "failed")
