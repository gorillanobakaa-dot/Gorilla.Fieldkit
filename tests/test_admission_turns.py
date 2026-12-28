"""G18.121: one turn at the heavy slot is one test or proof run.

2026-12-23: a job put 77 proof plans in one script under one `fieldkit guard`. It held the only slot for hours while four
jobs with one short proof each waited. These tests fail when the second run of a slot does not let a waiting job go first,
when it gives way with nobody waiting, or when a run gives the slot away while another run of the same slot still works."""
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from fieldkit import admission as A

ONE = {"admission": {"slots": 1}}


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(A, "POLL_S", 0.02)
    monkeypatch.delenv(A.NESTED, raising=False)
    monkeypatch.delenv(A.UNIT, raising=False)


def _until(check, what, s=20):
    end = time.monotonic() + s
    while not (got := check()):
        assert time.monotonic() < end, what
        time.sleep(0.01)
    return got


def guard(root, kind="build"):
    return A.admitted(kind, "script", root=root, local=ONE, temp_fn=lambda: None, say=lambda s: None)


def unit(root, kind="mutate", said=None):
    return A.admitted(kind, "one plan", root=root, local=ONE, temp_fn=lambda: None,
                      say=(said if said is not None else []).append)


class Waiter:
    """A job of another process that queues for the slot: its marker, and a thread that takes the slot when it is free."""

    def __init__(self, root, order):
        self.root, self.order, self.stop = root, order, threading.Event()
        d = root / "waiting"
        d.mkdir(parents=True, exist_ok=True)
        self.marker = d / f"{os.getppid()}.json"                   # a live process that is not this one
        import psutil
        who = f"{os.getppid()} {psutil.Process(os.getppid()).create_time():.3f}"
        self.marker.write_text(json.dumps({"pid": os.getppid(), "kind": "test", "label": "short", "who": who,
                                           "t": time.time() - 60}), encoding="utf-8")
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        while not self.stop.is_set():
            slot = A.take_in_turn(self.marker, 1, "test", "short", self.root)
            if slot:
                self.order.append("waiter")
                self.marker.unlink(missing_ok=True)
                time.sleep(0.05)
                slot.release()
                return
            time.sleep(0.01)

    def end(self):
        self.stop.set()
        self.thread.join()
        self.marker.unlink(missing_ok=True)


@pytest.fixture
def waiter(tmp_path):
    made = []

    def make(order):
        made.append(Waiter(tmp_path, order))
        return made[-1]
    yield make
    for w in made:
        w.end()


def test_the_second_run_of_a_slot_lets_the_waiting_job_go_first(tmp_path, waiter):
    order, said = [], []
    with guard(tmp_path):
        with unit(tmp_path):
            waiter(order)
            order.append("first")
        with unit(tmp_path, said=said):
            order.append("second")
            assert [h["label"] for h in A.holders(tmp_path)] == ["script"]      # it runs with the slot held again
        with unit(tmp_path):
            order.append("third")
    assert order == ["first", "waiter", "second", "third"]
    assert any("one test or proof run per turn" in s for s in said)
    assert A.holders(tmp_path) == [] and not list(tmp_path.glob("turn-*")) and not list(tmp_path.glob("rest-*"))


def test_the_first_run_of_a_slot_does_not_give_way(tmp_path, waiter):
    order = []
    with guard(tmp_path):
        waiter(order)
        with unit(tmp_path):
            order.append("first")
            time.sleep(0.2)
            assert order == ["first"]


def test_with_nobody_waiting_the_slot_is_kept(tmp_path):
    said = []
    with guard(tmp_path):
        for _ in range(3):
            with unit(tmp_path, said=said):
                pass
    assert said == []


def test_the_stages_of_a_build_never_give_way(tmp_path, waiter):
    order = []
    with guard(tmp_path):
        with unit(tmp_path):
            pass
        waiter(order)
        with unit(tmp_path, "build"):
            time.sleep(0.2)
            assert order == []


def test_a_run_inside_a_run_never_gives_the_slot_away(tmp_path, waiter):
    """The outer proof goes on while its inner test run starts: giving the slot away would put two heavy jobs on it."""
    order = []
    with guard(tmp_path):
        with unit(tmp_path):
            with unit(tmp_path, "test"):
                pass
            waiter(order)
            with unit(tmp_path, "test"):
                time.sleep(0.2)
                assert order == []


def test_a_holder_that_is_itself_one_run_never_gives_way_inside(tmp_path, waiter):
    order = []
    with guard(tmp_path, "mutate"):
        with unit(tmp_path, "test"):
            pass
        waiter(order)
        with unit(tmp_path, "test"):
            time.sleep(0.2)
            assert order == []
    assert A.UNIT not in os.environ


def test_beside_another_run_of_the_same_slot_nobody_gives_way(tmp_path, waiter):
    order = []
    with guard(tmp_path):
        with unit(tmp_path):
            pass
        beside = tmp_path / f"turn-{os.getpid()}.1.run"
        beside.write_text(A._me(), encoding="utf-8")                # another run of this slot, still going
        waiter(order)
        with unit(tmp_path):
            time.sleep(0.2)
            assert order == []
        beside.write_text(f"{os.getpid()} 1.000", encoding="utf-8")  # that run died; its number belongs to another now
        with unit(tmp_path):
            assert order == ["waiter"]


def test_turn_files_of_a_dead_process_with_this_number_are_cleared(tmp_path, waiter):
    order = []
    (tmp_path / f"turn-{os.getpid()}.done").write_text("", encoding="utf-8")
    with guard(tmp_path):
        waiter(order)
        with unit(tmp_path):                                        # the first run of THIS slot
            time.sleep(0.2)
            assert order == []


def test_a_holder_that_does_not_answer_keeps_its_slot_and_the_run_goes_on(tmp_path, monkeypatch, waiter):
    monkeypatch.setenv(A.NESTED, f"{os.getpid()}:0")                # an older Fieldkit holds the slot: no keeper answers
    (tmp_path / f"turn-{os.getpid()}.done").write_text("", encoding="utf-8")
    slot = A.try_take(1, "build", "old", tmp_path)
    order, looks = [], []
    waiter(order)
    try:
        with A.admitted("mutate", "p", root=tmp_path, say=lambda s: None, sleep=lambda s: looks.append(s)):
            order.append("ran")
        assert order == ["ran"] and len(looks) == A.GIVE_LOOKS
        assert not list(tmp_path.glob("rest-*"))
    finally:
        slot.release()


def test_three_programs_in_one_guarded_script_take_turns(tmp_path, monkeypatch, waiter):
    """The real shape: the guard is one process, each proof run is a program it starts."""
    monkeypatch.setattr(A, "base_slots", lambda local=None: 1)
    monkeypatch.setattr(A, "temperature", lambda: None)
    repo = str(Path(A.__file__).resolve().parents[1])
    child, out = tmp_path / "child.py", tmp_path / "order.txt"
    child.write_text(
        f"import sys\nsys.path.insert(0, {repo!r})\nfrom fieldkit import admission as A\nA.POLL_S = 0.02\n"
        "with A.admitted('mutate', 'p', root=sys.argv[1]):\n"
        "    held = [h.get('label') for h in A.holders(sys.argv[1])]\n"
        "    open(sys.argv[2], 'a').write(sys.argv[3] + ' ' + ','.join(map(str, held)) + '\\n')\n", encoding="utf-8")
    order = []

    def script(cmd, **kw):
        import subprocess
        for i in ("1", "2"):
            subprocess.run([sys.executable, str(child), str(tmp_path), str(out), i], check=True)
            if i == "1":
                waiter(order)
        return 0
    assert A.run(["script"], label="script", root=tmp_path, call=script) == 0
    assert out.read_text().split("\n")[:2] == ["1 script", "2 script"] and order == ["waiter"]


def test_g19_282_a_holder_stops_looking_when_no_waiter_is_left(tmp_path, monkeypatch):
    monkeypatch.setenv(A.NESTED, f"{os.getpid()}:0")
    (tmp_path / f"turn-{os.getpid()}.done").write_text("", encoding="utf-8")
    slot = A.try_take(1, "build", "old", tmp_path)
    looks = []
    try:
        monkeypatch.setattr(A, "waiting", lambda root=None: bool(looks == [] or len(looks) < 2))
        A._let_waiters_go(str(os.getpid()), tmp_path, lambda s: None, lambda s: looks.append(s))
        assert len(looks) == 2 < A.GIVE_LOOKS
    finally:
        slot.release()


def test_g19_282_the_give_back_bound_is_the_waiters_silence_limit():
    assert A.GIVE_LOOKS * A.POLL_S == A.SILENT_S
