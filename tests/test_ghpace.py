import json
import multiprocessing as mp
import os
import time

from fieldkit import ghpace, proc


def test_kind():
    assert ghpace.kind(["pr", "create", "-t", "x"]) == "write"
    assert ghpace.kind(["api", "-X", "POST", "x"]) == "write"
    assert ghpace.kind(["api", "repos/a/b"]) == "read"
    assert ghpace.kind(["pr", "view", "1"]) == "read"
    assert ghpace.is_gh(["C:/x/gh.exe", "pr"]) and not ghpace.is_gh(["git"])


def _worker(d, n):
    os.environ["FIELDKIT_GH_PACE_DIR"] = d
    os.environ.pop("FIELDKIT_GH_PACE", None)
    for _ in range(n):
        ghpace.wait("read")


def test_parallel_callers_stay_under_pace(tmp_path):
    ps = [mp.Process(target=_worker, args=(str(tmp_path), 4)) for _ in range(4)]
    for p in ps:
        p.start()
    for p in ps:
        p.join(60)
    ts = sorted(json.loads(x)["t"] for x in (tmp_path / "calls.jsonl").read_text().splitlines())
    assert len(ts) == 16
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    assert min(gaps) >= ghpace.READ_GAP_S - 0.05, min(gaps)


def test_write_gap_and_stats(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)
    t = time.time()
    ghpace.wait("write")
    ghpace.wait("write")
    assert time.time() - t >= ghpace.WRITE_GAP_S - 0.05
    assert ghpace.per_minute()["writes"] == 2


def test_proc_paces_gh_only(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)
    proc._paced((["git", "status"],))
    assert not (tmp_path / "calls.jsonl").exists()
    proc._paced((["gh", "pr", "view"],))
    assert (tmp_path / "calls.jsonl").exists()


def test_stale_lock_taken_over(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)
    lock = tmp_path / "pace.lock"
    lock.write_text("")
    old = time.time() - 100
    os.utime(lock, (old, old))
    ghpace.wait("read")
    assert (tmp_path / "calls.jsonl").exists()


SAID = "gh: You have exceeded a secondary rate limit. Please wait a few minutes before you try again. (HTTP 403)"


def _on(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)


def test_one_refusal_holds_every_caller_and_grows_when_it_comes_back(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    now, slept = [1000.0], []
    clock = lambda: now[0]                                                    # noqa: E731

    def sleep(s):
        slept.append(s)
        now[0] += s
    assert not ghpace.refused("HTTP 404: Not Found", clock=clock) and ghpace.hold_left(clock) == 0
    assert ghpace.refused(SAID, clock=clock) and ghpace.hold_left(clock) == 60
    now[0] += 10
    ghpace.refused(SAID, clock=clock)                                         # a call already under way: nothing new
    assert ghpace.hold_left(clock) == 50
    ghpace.wait("read", clock, sleep)
    assert sum(slept) >= 50 and ghpace.hold_left(clock) == 0
    ghpace.refused(SAID, clock=clock)
    assert ghpace.hold_left(clock) == 120
    now[0] += 5000
    ghpace.refused(SAID, "300", clock=clock)
    assert ghpace.hold_left(clock) == 300


def _hold_for(tmp_path, secs):
    (tmp_path / "hold.json").write_text(json.dumps({"until": time.time() + secs, "secs": 60}))


def test_a_refused_gh_child_writes_the_hold_and_a_short_caller_does_not_hang(tmp_path, monkeypatch):
    import subprocess
    _on(tmp_path, monkeypatch)
    ran = []

    def fake(*a, **kw):
        ran.append(a[0])
        return subprocess.CompletedProcess(a[0], 1, "", SAID)
    monkeypatch.setattr(proc.subprocess, "run", fake)
    proc.run(["gh", "api", "x"], capture_output=True, text=True)
    assert 50 < ghpace.hold_left() <= 60
    _hold_for(tmp_path, 4)
    t = time.time()
    proc.run(["git", "status"], timeout=5)
    assert len(ran) == 2 and time.time() - t < 1                              # git never waits for GitHub
    proc.run(["gh", "api", "y"], capture_output=True, text=True, timeout=0.3)
    assert len(ran) == 3 and 0.25 <= time.time() - t < 3, "its own limit is waited, never the whole hold, never an error"
    proc.run(["gh", "api", "z"], capture_output=True, text=True)
    assert time.time() - t >= 3.5, "a caller without a limit waits the hold out"


def test_a_program_with_a_wall_clock_and_a_checked_call_are_covered_too(tmp_path, monkeypatch):
    import subprocess
    _on(tmp_path, monkeypatch)

    def fake(*a, **kw):
        raise subprocess.CalledProcessError(1, a[0], "", SAID)
    monkeypatch.setattr(proc.subprocess, "run", fake)
    try:
        proc.run(["gh", "api", "x"], capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError:
        pass
    assert 50 < ghpace.hold_left() <= 60
    _hold_for(tmp_path, 4)
    monkeypatch.setattr(proc.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, "", ""))
    monkeypatch.setattr(proc.subprocess, "call", lambda *a, **kw: 0)
    monkeypatch.setattr(proc.subprocess, "check_call", lambda *a, **kw: 0)
    monkeypatch.setattr(proc, "_deadline", time.monotonic() + 0.3)
    t = time.time()
    for start in (proc.run, proc.check_output, proc.call, proc.check_call):
        start(["gh", "api", "y"])
    assert time.time() - t < 3, "a program with a wall clock waited the hold out"


def test_the_call_log_does_not_grow_without_an_end(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    monkeypatch.setattr(ghpace, "LOG_MOST", 150)
    for _ in range(12):
        ghpace.wait("read")
    rows = (tmp_path / "calls.jsonl").read_text().splitlines()
    assert 1 <= len(rows) <= 5 and all(json.loads(r)["kind"] == "read" for r in rows), "whole lines only, the newest kept"


def test_live_holder_lock_is_never_taken_by_age(tmp_path):
    lock = tmp_path / "pace.lock"
    lock.write_text(str(os.getpid()))
    old = time.time() - 3600
    os.utime(lock, (old, old))
    assert not ghpace._holder_gone(lock, time.time)


def test_dead_holder_lock_is_taken(tmp_path):
    lock = tmp_path / "pace.lock"
    lock.write_text("2147483000")
    assert ghpace._holder_gone(lock, time.time)


def test_broken_pace_is_logged_unpaced(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)
    monkeypatch.setattr(ghpace, "_lock", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert ghpace.wait("read") == 0.0
    assert ghpace.per_minute()["unpaced"] == 1
