"""The machine-wide gate for heavy jobs (stage O4, 2026-10-26): N slots held with OS locks, the rest queue, a hot CPU
is offered one fewer, a nested job never waits on itself, and a slot dies with its process."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from fieldkit import admission as A


def test_base_slots_from_cores_and_ram():
    assert A.base_slots({}, cores=4, ram_gb=16) == 2           # the laptop default
    assert A.base_slots({}, cores=2, ram_gb=16) == 1           # two cores: one heavy job
    assert A.base_slots({}, cores=8, ram_gb=4) == 1            # 4 GB (the Air): one
    assert A.base_slots({}, cores=1, ram_gb=1) == 1            # never zero
    assert A.base_slots({}, cores=32, ram_gb=128) == 2         # capped at 2 without a setting


def test_base_slots_setting_wins_and_bad_values_are_ignored():
    assert A.base_slots({"admission": {"slots": 4}}, cores=2, ram_gb=2) == 4
    assert A.base_slots({"admission": {"slots": 0}}, cores=4, ram_gb=16) == 2
    assert A.base_slots({"admission": {"slots": 99}}, cores=4, ram_gb=16) == 2
    assert A.base_slots({"admission": {"slots": "x"}}, cores=4, ram_gb=16) == 2


def test_hot_cpu_is_offered_one_fewer_never_zero():
    assert A.offered(2, 69.9, 70.0) == 2
    assert A.offered(2, 70.0, 70.0) == 1
    assert A.offered(1, 95.0, 70.0) == 1
    assert A.offered(2, None, 70.0) == 2                       # no reading: the gate does not invent heat


def test_slots_fill_then_refuse_then_free(tmp_path):
    a = A.try_take(2, "test", "one", tmp_path)
    b = A.try_take(2, "mutate", "two", tmp_path)
    assert a and b and a.i != b.i
    assert A.try_take(2, "build", "three", tmp_path) is None
    held = A.holders(tmp_path)
    assert sorted(h["kind"] for h in held) == ["mutate", "test"]
    assert all(h["pid"] == os.getpid() for h in held)
    a.release()
    assert [h["kind"] for h in A.holders(tmp_path)] == ["mutate"]
    c = A.try_take(2, "build", "three", tmp_path)
    assert c and c.i == a.i
    b.release()
    c.release()
    assert A.holders(tmp_path) == []


def test_a_slot_dies_with_its_process(tmp_path):
    code = ("import sys,time; from fieldkit import admission as A; s=A.try_take(1,'test','child',sys.argv[1]); "
            "print('held' if s else 'none', flush=True); time.sleep(30)")
    p = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], stdout=subprocess.PIPE, text=True,
                         cwd=os.path.dirname(os.path.dirname(A.__file__)))
    try:
        assert p.stdout.readline().strip() == "held"
        assert A.try_take(1, "test", "me", tmp_path) is None   # another process holds it
        assert [h["label"] for h in A.holders(tmp_path)] == ["child"]
    finally:
        p.kill()
        p.wait()
    s = A.try_take(1, "test", "me", tmp_path)                  # killed: no stale slot to clean
    assert s
    s.release()


def test_queued_job_waits_says_one_line_and_never_asks(tmp_path):
    other = A.try_take(1, "test", "suite", tmp_path)
    said, sleeps = [], []

    def sleep(s):
        sleeps.append(s)
        if len(sleeps) == 3:
            other.release()                                   # the running job ends after three polls
    with A.admitted("mutate", "m", root=tmp_path, say=said.append, sleep=sleep, temp_fn=lambda: None,
                    local={"admission": {"slots": 1}}) as slot:
        assert slot is not None
        assert os.environ[A.NESTED].endswith(f":{slot.i}")
        assert A.waiting(tmp_path) == []                       # no longer queued once admitted
    assert len(sleeps) == 3
    assert said[0].startswith("ADMISSION  queued: mutate m waits for a slot (held: test suite)")
    assert said[1].startswith("ADMISSION  admitted after")
    assert len(said) == 2                                     # one line queued, one admitted: no chatter
    assert A.NESTED not in os.environ
    assert A.holders(tmp_path) == []


def _bounded(n=50):
    calls = []

    def sleep(s):
        calls.append(s)
        if len(calls) > n:
            raise AssertionError("never gave up")
    return sleep


def test_wait_limit_gives_up_without_running(tmp_path):
    other = A.try_take(1, "test", "suite", tmp_path)
    t, polls = [0], []

    def sleep(s):
        polls.append(s)
        t[0] += 5
        if len(polls) > 50:
            raise AssertionError("waited past --wait")
    with pytest.raises(TimeoutError):
        with A.admitted("build", "b", wait=10, root=tmp_path, say=lambda s: None, sleep=sleep,
                        now=lambda: t[0], temp_fn=lambda: None, local={"admission": {"slots": 1}}):
            pytest.fail("ran without a slot")
    assert len(polls) == 2                                    # 0, 5, 10 s: gave up at the limit
    assert A.waiting(tmp_path) == []
    other.release()


def test_run_returns_tempfail_and_starts_nothing_when_no_slot(tmp_path, monkeypatch):
    other = A.try_take(1, "test", "suite", tmp_path)
    monkeypatch.setattr(A, "base_slots", lambda local=None: 1)
    monkeypatch.setattr(A, "POLL_S", 0.01)
    started = []
    assert A.run(["x"], wait=0.05, root=tmp_path, call=started.append) == 75
    assert started == []
    other.release()


def test_nested_job_takes_no_second_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "temperature", lambda: None)
    with A.admitted("build", "guard", root=tmp_path, local={"admission": {"slots": 1}}, temp_fn=lambda: None):
        with A.admitted("test", "suite", root=tmp_path, local={"admission": {"slots": 1}}, wait=0,
                        temp_fn=lambda: None) as inner:
            assert inner is None                              # passed through: the guard's slot covers it
        assert len(A.holders(tmp_path)) == 1


def test_hot_cpu_queues_the_second_job(tmp_path):
    first = A.try_take(2, "build", "one", tmp_path)
    with pytest.raises(TimeoutError):
        with A.admitted("test", "two", wait=0, root=tmp_path, say=lambda s: None, sleep=_bounded(),
                        temp_fn=lambda: 80.0, local={"admission": {"slots": 2}, "thermal": {"build_target": 67}}):
            pytest.fail("a hot computer started a second heavy job")
    with A.admitted("test", "two", wait=0, root=tmp_path, say=lambda s: None, sleep=lambda s: None,
                    temp_fn=lambda: 60.0, local={"admission": {"slots": 2}}) as s:
        assert s is not None
    first.release()


def test_waiting_drops_dead_markers(tmp_path):
    d = tmp_path / "waiting"
    d.mkdir()
    (d / "1.json").write_text(json.dumps({"pid": 1, "kind": "test"}))
    (d / "2.json").write_text(json.dumps({"pid": 2, "kind": "mutate"}))
    assert [w["kind"] for w in A.waiting(tmp_path, alive=lambda pid: pid == 2)] == ["mutate"]
    assert not (d / "1.json").exists()


@pytest.mark.parametrize("bad", ["/etc", "../x", "tests/../../x", "--rootdir=/"])
def test_suite_paths_stay_inside_the_tree(bad):
    with pytest.raises(ValueError):
        A.suite_cmd([bad])


def test_suite_cmd_is_pytest_of_the_current_folder():
    cmd = A.suite_cmd(["tests/test_x.py"], basetemp="/bt")
    assert cmd[:3] == [sys.executable, "-m", "pytest"] and cmd[-1] == "tests/test_x.py" and "/bt" in cmd


def test_status_lines_name_holders_and_the_hot_rule(tmp_path):
    s = A.try_take(2, "mutate", "m1", tmp_path)
    st = A.state(root=tmp_path, local={"admission": {"slots": 2}}, temp_c=75.0)
    out = A.lines(st)
    assert out[0].startswith("ADMISSION  1 of 1 slot(s) held (2 on this computer; 75 C >= 70 C, one fewer offered)")
    assert "mutate m1" in out[1]
    assert st["free"] == 0
    s.release()


@pytest.mark.skipif(sys.platform != "win32" or not os.path.isfile(os.path.join(os.path.dirname(sys.executable),
                                                                              "pythonw.exe")),
                    reason="pythonw.exe exists on Windows only")
def test_under_pythonw_admit_suite_s_pytest_keeps_its_output(tmp_path):
    # C3/I6 (2026-10-28): every run job on the L15 worker (pythonw.exe) failed exit 1 in seconds with no output and
    # no report: `admit suite` started `pythonw -m pytest` with inherited handles, which under pythonw are none
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    root = os.path.dirname(os.path.dirname(os.path.abspath(A.__file__)))
    script = ("import sys\n"
              "from fieldkit import admission as A\n"
              "sys.exit(A.run([sys.executable, '-c', 'print(\"child said it\")'], root=sys.argv[1]))\n")
    out = tmp_path / "out.txt"
    env = {k: v for k, v in os.environ.items() if k != A.NESTED}
    env["PYTHONPATH"] = root
    with open(out, "wb") as f:
        rc = subprocess.call([pyw, "-c", script, str(tmp_path / "slots")], stdin=subprocess.DEVNULL, stdout=f,
                             stderr=subprocess.STDOUT, env=env, timeout=120)
    assert rc == 0 and "child said it" in out.read_text(encoding="utf-8", errors="replace")


def test_std_handles_hands_over_real_descriptors_only_and_only_on_windows(tmp_path):
    import io
    from fieldkit.core.proc import std_handles
    with open(tmp_path / "o.txt", "w") as real:
        assert std_handles((None, real, io.StringIO()), platform="win32") == {"stdout": real.fileno()}
        assert std_handles((None, real, real), platform="linux") == {}


def test_status_explains_more_held_than_offered():
    """2026-11-08 'ADMISSION  2 of 1 slot(s) held': two slots taken while cool, one fewer offered once hot - by design."""
    st = {"held": 2, "offered": 1, "slots": 2, "temp_c": 75.0, "hot": 70.0, "waiting": [], "holders": []}
    out = A.lines(st)
    assert out[0].startswith("ADMISSION  2 of 1 slot(s) held") and "started before the heat" in out[1]
    st["held"] = 1
    assert len(A.lines(st)) == 1


ONE = {"admission": {"slots": 1}}


def _until(check, what, s=20):
    end = time.monotonic() + s
    while not (got := check()):
        assert time.monotonic() < end, what
        time.sleep(0.02)
    return got


def test_a_job_that_only_waits_gives_its_slot_to_the_next_job(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "POLL_S", 0.02)
    quiet = {"say": lambda s: None}
    with A.admitted("build", "waiter", root=tmp_path, local=ONE, temp_fn=lambda: None, **quiet):
        assert A.try_take(1, "test", "next", tmp_path) is None             # it works: nobody else may start
        with A.resting("CI", tmp_path, **quiet) as rests:
            assert rests
            other = _until(lambda: A.try_take(1, "test", "next", tmp_path), "the waiting job kept its slot")
            threading.Timer(0.3, other.release).start()
        assert [h["label"] for h in A.holders(tmp_path)] == ["waiter"]     # working again only with the slot held
        assert A.waiting(tmp_path) == []
    assert A.holders(tmp_path) == [] and not list(tmp_path.glob("rest-*"))


def test_the_slot_of_a_parent_process_is_given_back_too(tmp_path, monkeypatch):
    """`fieldkit guard -- CMD`: the guard holds the slot, the command inside it is the one that waits."""
    monkeypatch.setattr(A, "POLL_S", 0.02)
    monkeypatch.setattr(A, "base_slots", lambda local=None: 1)
    monkeypatch.setattr(A, "temperature", lambda: None)
    repo = str(Path(A.__file__).resolve().parents[1])
    child = tmp_path / "child.py"
    child.write_text(
        f"import sys, time\nsys.path.insert(0, {repo!r})\n"
        "from fieldkit import admission as A\nA.POLL_S = 0.02\nroot = sys.argv[1]\n"
        "with A.resting('CI', root):\n    end = time.monotonic() + 20\n"
        "    while not (s := A.try_take(1, 'test', 'next', root)):\n"
        "        if time.monotonic() > end: sys.exit(4)\n        time.sleep(0.02)\n    s.release()\n"
        "sys.exit(0 if [h['label'] for h in A.holders(root)] == ['guard'] else 5)\n", encoding="utf-8")
    assert A.run([sys.executable, str(child), str(tmp_path / "gate")], label="guard", root=tmp_path / "gate") == 0


def test_a_waiter_that_died_does_not_leave_the_job_without_a_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "POLL_S", 0.02)
    with A.admitted("build", "job", root=tmp_path, local=ONE, temp_fn=lambda: None, say=lambda s: None):
        (tmp_path / f"rest-{os.getpid()}.ask").write_text(f"{os.getpid()} 1.000", encoding="utf-8")   # a reused pid
        _until(lambda: not list(tmp_path.glob("rest-*")), "the dead waiter's file stayed")
        assert [h["label"] for h in A.holders(tmp_path)] == ["job"]


def test_an_error_in_one_look_does_not_end_the_keeper(tmp_path, monkeypatch, capsys):
    """Second read of my own merges, 2026-12-22: the keeper caught OSError only. One other error (the temperature
    read is a sensor) ended its thread, the slot was never taken again, and the job that rested waited for ever."""
    monkeypatch.setattr(A, "POLL_S", 0.02)
    reads = []

    def temp():
        reads.append(1)
        if len(reads) == 2:                                                # the first read admits; the second is the
            raise RuntimeError("sensor gone")                              # keeper taking the slot again
        return None
    with A.admitted("build", "job", root=tmp_path, local=ONE, temp_fn=temp, say=lambda s: None):
        with A.resting("CI", tmp_path, say=lambda s: None, sleep=lambda s: (_until(lambda: len(reads) > 2, "the keeper ended"),
                                                                             time.sleep(0.05))) as rests:
            assert rests
            _until(lambda: A.holders(tmp_path) == [], "the slot was not given back")
        assert [h["label"] for h in A.holders(tmp_path)] == ["job"]         # working again with the slot held
    assert "sensor gone" in capsys.readouterr().err and not list(tmp_path.glob("rest-*"))


def test_files_left_by_an_earlier_process_of_the_same_number_are_cleared(tmp_path, monkeypatch):
    """A holder killed hard leaves rest-PID.free; a later job with that number would never rest (it sees a rest going)."""
    monkeypatch.setattr(A, "POLL_S", 0.02)
    for end in ("ask", "free", "back"):
        (tmp_path / f"rest-{os.getpid()}.{end}").write_text("1 1.000", encoding="utf-8")
    with A.admitted("build", "job", root=tmp_path, local=ONE, temp_fn=lambda: None, say=lambda s: None):
        assert not list(tmp_path.glob("rest-*"))
        with A.resting("CI", tmp_path, say=lambda s: None) as rests:
            assert rests
        assert [h["label"] for h in A.holders(tmp_path)] == ["job"]


def test_resting_never_hangs_on_a_holder_that_does_not_answer(tmp_path, monkeypatch):
    monkeypatch.setenv(A.NESTED, f"{os.getpid()}:0")                       # an older Fieldkit holds the slot
    with A.resting("CI", tmp_path, say=lambda s: None, sleep=_bounded(0)) as rests:
        assert rests
    assert not list(tmp_path.glob("rest-*"))
    monkeypatch.delenv(A.NESTED)
    with A.resting("CI", tmp_path) as rests:
        assert rests is False                                              # no slot: nothing to give back


def test_a_slot_asked_back_while_it_is_held_is_answered(tmp_path, monkeypatch):
    """2026-12-22: the proof of this gate hung for 25 minutes: the waiter asked, the holder had never let go."""
    monkeypatch.setattr(A, "POLL_S", 0.02)
    with A.admitted("build", "job", root=tmp_path, local=ONE, temp_fn=lambda: None, say=lambda s: None):
        back = tmp_path / f"rest-{os.getpid()}.back"
        back.write_text("x", encoding="utf-8")
        _until(lambda: not back.exists(), "the waiter would wait for ever")
        assert [h["label"] for h in A.holders(tmp_path)] == ["job"]


def _waiter(root, pid, t, who=None, seen=None):
    """The marker of a queued job as `_mark_waiting` writes it. `who`: this live process unless given; "" = none."""
    d = Path(root) / "waiting"
    d.mkdir(exist_ok=True)
    p = d / f"{pid}.json"
    row = {"pid": pid, "kind": "test", "label": "earlier", "t": t, "who": A._me() if who is None else who}
    p.write_text(json.dumps({k: v for k, v in row.items() if v != ""}), encoding="utf-8")
    if seen is not None:
        os.utime(p, (seen, seen))
    return p


def test_g17_88_a_job_that_came_later_never_takes_the_slot_before_one_that_waits(tmp_path):
    """2026-12-23: one proof waited from 02:45 to 03:20 while three that came at 02:59, 03:00 and 03:19 ran before it."""
    first = _waiter(tmp_path, 111, time.time() - 600)                     # queued ten minutes ago, still looking
    assert A.take_in_turn(None, 1, "test", "late", tmp_path) is None      # a slot is free, and it is not the newcomer's
    assert A.holders(tmp_path) == []
    mine = _waiter(tmp_path, 222, time.time())
    assert A.take_in_turn(mine, 1, "test", "late", tmp_path) is None      # queued now: still behind the first
    assert [w["pid"] for w in A.ahead(mine, tmp_path)] == [111]
    assert A.ahead(first, tmp_path) == []                                 # nobody is before the first in line
    s = A.take_in_turn(first, 1, "test", "earlier", tmp_path)             # so it takes the slot though a later one waits
    assert s
    s.release()
    first.unlink()                                                        # it left the queue: now the next one's turn
    s = A.take_in_turn(mine, 1, "test", "late", tmp_path)
    assert s
    s.release()


def test_g17_88_a_new_job_queues_behind_an_earlier_one_though_a_slot_is_free(tmp_path):
    first = _waiter(tmp_path, 111, time.time() - 600)
    said, sleeps = [], []

    def sleep(s):
        sleeps.append(s)
        if len(sleeps) == 3:
            first.unlink()                                                # the earlier job got its slot after three looks
    with A.admitted("mutate", "m", root=tmp_path, say=said.append, sleep=sleep, temp_fn=lambda: None, local=ONE) as slot:
        assert slot is not None
    assert len(sleeps) == 3
    assert said[0].startswith("ADMISSION  queued: mutate m waits for a slot") and "1 job(s) that came earlier go first" in said[0]
    assert A.holders(tmp_path) == [] and A.waiting(tmp_path) == []


@pytest.mark.parametrize("why, kw", [
    ("its process is gone", {"who": "999999 1.000"}),
    ("it has not looked for a long time: stopped or hung", {"seen": time.time() - 10 * A.SILENT_S}),
    ("an older Fieldkit wrote it, with no start time, and takes whatever slot it finds", {"who": ""}),
])
def test_g17_88_a_waiter_that_is_not_there_never_holds_the_queue(tmp_path, why, kw):
    """With 1,000 jobs in line for months, one marker left behind must not stop every heavy command for ever."""
    _waiter(tmp_path, 111, time.time() - 600, **kw)
    s = A.take_in_turn(None, 1, "test", "late", tmp_path)
    assert s, why
    s.release()


def test_g17_88_each_look_shows_the_waiter_is_still_there(tmp_path):
    old = time.time() - 10 * A.SILENT_S
    mine = _waiter(tmp_path, 222, old, seen=old)
    other = A.try_take(1, "test", "suite", tmp_path)
    assert A.take_in_turn(mine, 1, "test", "m", tmp_path) is None         # no slot yet: it looked
    assert time.time() - mine.stat().st_mtime < A.SILENT_S
    assert [w["pid"] for w in A.ahead(None, tmp_path)] == [222]           # so a newcomer goes behind it
    other.release()


def test_g17_88_a_queued_job_writes_when_it_came_and_which_process_it_is(tmp_path):
    w = json.loads(A._mark_waiting("test", "x", tmp_path).read_text(encoding="utf-8"))
    assert A._lives(w["who"]) and abs(w["t"] - time.time()) < 60
    assert [x["pid"] for x in A.ahead(None, tmp_path)] == [os.getpid()]


def test_g17_88_a_job_that_rested_takes_its_slot_back_in_its_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "POLL_S", 0.02)
    quiet = {"say": lambda s: None}
    with A.admitted("build", "waiter", root=tmp_path, local=ONE, temp_fn=lambda: None, **quiet):
        with A.resting("CI", tmp_path, **quiet) as rests:
            assert rests
            other = _until(lambda: A.try_take(1, "test", "next", tmp_path), "the waiting job kept its slot")
            first = _waiter(tmp_path, 111, time.time() - 600)             # queued while this job only waited
            other.release()                                               # the slot is free: it is the first one's
            threading.Timer(0.5, first.unlink).start()
        assert not first.exists()                                         # held again only after the earlier one left
        assert [h["label"] for h in A.holders(tmp_path)] == ["waiter"]
    assert A.holders(tmp_path) == [] and A.waiting(tmp_path) == []


def test_g19_282_no_wait_means_queued_and_a_drop_names_the_next_step(tmp_path, monkeypatch, capsys):
    other = A.try_take(1, "test", "suite", tmp_path)
    monkeypatch.setattr(A, "base_slots", lambda local=None: 1)
    monkeypatch.setattr(A, "POLL_S", 0.01)
    assert A.run(["x"], wait=0.05, root=tmp_path, call=lambda *a, **k: 0) == 75
    assert "NEXT: run the same command again without --wait" in capsys.readouterr().out
    other.release()


def test_g19_282_a_slots_setting_above_the_limit_is_said(capsys):
    assert A.base_slots({"admission": {"slots": 99}}, cores=4, ram_gb=16) == 2
    assert "slots 99 is above the limit 16" in capsys.readouterr().err


def test_g19_499_waiting_marker_whose_number_was_reused_is_not_counted(tmp_path, monkeypatch):
    import json
    from fieldkit import admission
    from fieldkit.core import proc as coreproc
    d = tmp_path / "waiting"
    d.mkdir()
    (d / "me.json").write_text(json.dumps({"pid": 2_000_000_001, "t": 1000.0}), encoding="utf-8")
    monkeypatch.setattr("psutil.pid_exists", lambda pid: True)
    monkeypatch.setattr(coreproc, "create_time", lambda pid, how=None: 5000.0)
    assert admission.waiting(tmp_path) == []
    assert not (d / "me.json").exists()
