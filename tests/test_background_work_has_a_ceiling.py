"""Background work never takes more than its share of the processor, on two slow cores too (owner 2026-12-30: "do the
math for the older processors"). Mutations: tests/background_ceiling_mutations.yaml"""
import sys
import uuid
from pathlib import Path

import pytest

from fieldkit import proc
from fieldkit.core import ceiling
from fieldkit.hog import registry

ROOT = Path(__file__).resolve().parent.parent
#: a held program and one it starts, both busy; prints processor seconds and seconds, the child's own included
BUSY = """
import subprocess, sys, time
from fieldkit.core import ceiling
from fieldkit.hog import registry
assert ceiling.hold(share={share}, name={name!r})
loop = "import time\\nx = 0\\nt = time.process_time()\\nwhile time.process_time() - t < 0.4: x += 1"
import os
t, c = time.monotonic(), time.process_time()
for _ in range(3):
    subprocess.run([sys.executable, "-c", loop])
while time.process_time() - c < 0.4:
    pass
if sys.platform != "win32":
    time.sleep(1.2)
print(time.monotonic() - t)
"""


def test_a_held_program_and_its_children_stay_under_the_share():
    import os
    share = 0.4 / os.cpu_count()                       # 0.4 of one core: a fifth of a laptop with two
    code = BUSY.format(share=share, name=f"Local\\fk-test-{uuid.uuid4().hex}")
    out = proc.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert float(out.stdout) >= 2.4, "1.6 seconds of work at 0.4 of a core need about 4 seconds"


def test_what_is_over_the_share_is_paid_back_and_what_is_under_it_is_not():
    now, spent, slept = [0.0], [0.0], []
    p = ceiling.Pace(0.2, cores=2, used=lambda: spent[0], clock=lambda: now[0], sleep=slept.append)
    now[0], spent[0] = 1.0, 1.0                        # one core busy for a second: 2.5 s at 0.4 of a core, 1 has passed
    p.look()
    assert slept == [pytest.approx(1.5)]
    now[0], spent[0] = 11.0, 1.1
    p.look()
    assert len(slept) == 1


@pytest.mark.parametrize("line, held", [
    ("keeper tick --scheduled", True), ("task watch --act --scheduled", True), ("ship push --auto", True),
    ("--json ship preflight", True), ("ship ci-wait 12", False), ("keeper status", False), ("printer", False), ("", False)])
def test_background_commands_are_held_and_a_persons_command_is_not(line, held):
    assert ceiling.wanted(line.split()) is held


def test_a_person_who_waits_and_githubs_computers_are_never_held(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("FIELDKIT_LOWPRIO", raising=False)
    monkeypatch.delitem(sys.modules, "pytest")
    assert ceiling.allowed()
    monkeypatch.setenv("CI", "true")
    assert not ceiling.allowed()
    monkeypatch.delenv("CI")
    monkeypatch.setenv("FIELDKIT_LOWPRIO", "0")
    assert not ceiling.allowed()


def test_every_loop_that_counts_its_cost_is_held(monkeypatch):
    asked = []
    monkeypatch.setattr(ceiling, "hold_loop", lambda: asked.append(1))
    monkeypatch.setitem(registry._KIDS, "job", 1)
    registry.count_children()
    assert asked == [1]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps a started program in its starter's group")
def test_a_program_that_must_outlive_held_work_leaves_the_group(monkeypatch):
    monkeypatch.setitem(ceiling._held, "on", True)
    monkeypatch.setitem(registry._KIDS, "job", None)
    assert proc._prepare({"creationflags": proc.BACKGROUND})["creationflags"] & proc.BREAKAWAY


def test_the_share_is_less_than_half_a_core_of_a_two_core_laptop():
    assert ceiling.SHARE * 2 <= 0.5
