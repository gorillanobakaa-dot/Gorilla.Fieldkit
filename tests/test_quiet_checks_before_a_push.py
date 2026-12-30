"""The checks before a push are not heard: slow clock, for the programs they start too, and only the changed files read.

Owner 2026-12-30: "the processor keeps spiking up to 50, 60, 70 ... I can also hear it".
Mutations: tests/quiet_checks_before_a_push_mutations.yaml
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit import proc
from fieldkit.core import lowprio
from fieldkit.desk import winonly
from fieldkit.lifecycle import timers
from fieldkit.method import shippreflight as sp

ROOT = Path(__file__).resolve().parent.parent
ASK = """
import ctypes, os, sys
import fieldkit
if sys.platform != "win32":
    print(os.nice(0) >= 10)
else:
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint]
    word = (ctypes.c_ulong * 3)(1, 0, 0)
    k.GetProcessInformation(k.GetCurrentProcess(), 4, word, 12)
    print(word[2] == 1)
"""


def child():
    return proc.run([sys.executable, "-c", ASK], cwd=ROOT, capture_output=True, text=True).stdout.strip()


@pytest.fixture(autouse=True)
def plain(monkeypatch):
    monkeypatch.delenv("FIELDKIT_LOWPRIO", raising=False)
    monkeypatch.delenv(lowprio.QUIET, raising=False)


def test_a_program_started_inside_is_quiet_and_one_started_after_is_not():
    if sys.platform != "win32" and os.nice(0) >= 10:
        pytest.skip("this test run itself is already at a low priority")
    with lowprio.quietly():
        assert child() == "True"
    assert child() == "False"


def test_an_inner_block_leaves_the_outer_one_quiet(monkeypatch):
    clock = []
    monkeypatch.setattr(lowprio, "slow_clock", lambda on=True: clock.append(on))
    with lowprio.quietly():
        with lowprio.quietly():
            pass
        assert os.environ[lowprio.QUIET] == "1" and False not in clock
    assert lowprio.QUIET not in os.environ and clock[-1] is False


def test_the_checks_run_quietly_and_a_slow_one_that_moves_is_not_ended(tmp_path):
    seen = []

    def run(argv, **kw):
        seen.append((os.environ.get(lowprio.QUIET), kw.get("moving")))
        return subprocess.CompletedProcess(argv, 0, "", "")

    gate = {"id": "x", "cmd": ["tool"], "fix": "f"}
    assert sp.preflight(tmp_path, gates=[gate], files=["a.py"], run=run)["ok"]
    assert seen == [("1", True)] and lowprio.QUIET not in os.environ


BARE = "import subprocess\n\n\ndef go(pid):\n    subprocess.run(['netsh', str(pid)])\n"
STOP = "import time\n\n\ndef go(p, began):\n    if time.time() - began > 9:\n        p.kill()\n"


def test_two_whole_tree_checks_read_the_change_only(tmp_path):
    (tmp_path / "fieldkit").mkdir()
    for name, text in {"bare.py": BARE, "stop.py": STOP, "clean.py": "x = 1\n"}.items():
        (tmp_path / "fieldkit" / name).write_text(text, encoding="utf-8")
    clean = {"fieldkit/clean.py", "fieldkit/gone.py", "docs/x.md"}
    assert winonly.sites(tmp_path) and winonly.sites(tmp_path, {"fieldkit/bare.py"}) == winonly.sites(tmp_path)
    assert winonly.sites(tmp_path, clean) == {}
    root = tmp_path / "fieldkit"
    assert timers.scan(root) and timers.scan(root, {"fieldkit/stop.py"}) == timers.scan(root)
    assert timers.scan(root, clean) == {}


def test_an_entry_of_a_file_that_was_not_read_is_not_called_gone():
    base = {"fieldkit/a.py::go::taskkill": "a person runs it at a console"}
    assert winonly.problems({}, base, only={"fieldkit/b.py"}) == []
    assert winonly.problems({}, base, only={"fieldkit/a.py"}) and winonly.problems({}, base)


def test_both_checks_are_given_the_change_and_their_lists_read_every_file(tmp_path, monkeypatch, capsys):
    gates = {g["id"]: g for g in sp.load()}
    assert gates["timers"]["changed_arg"] == gates["linux-path"]["changed_arg"] == "--changed"
    read = []
    monkeypatch.setattr(sp, "product_files", lambda root, only=None: read.append(only) or [])
    monkeypatch.setattr(timers, "check", lambda only=None: read.append(only) or [])
    listed = tmp_path / "l.txt"
    listed.write_text("fieldkit/many.py\n", encoding="utf-8")
    timers.main(["check", "--changed", str(listed)])
    winonly.main(["--changed", str(listed)])
    assert read == [{"fieldkit/many.py"}] * 2
    read.clear()
    listed.write_text("fieldkit/lifecycle/timers.yaml\nfieldkit/desk/winonly_baseline.yaml\n", encoding="utf-8")
    timers.main(["check", "--changed", str(listed)])
    winonly.main(["--changed", str(listed)])
    assert read == [None, None]
