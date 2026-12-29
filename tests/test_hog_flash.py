"""Windows that open and close by themselves (2026-12-08): the program behind them, the known cause, and the test that
stops itself (fieldkit/hog/flash.py, window_causes.yaml)."""
import json
import os
import subprocess
import sys
import threading
import time

import psutil
import pytest

from fieldkit import proc
from fieldkit.hog import flash

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")


def prog(pid, cmd, cwd=""):
    return {"pid": pid, "name": cmd.split()[0], "cmd": cmd, "cwd": str(cwd)}


def copy(tmp_path, name, text):
    d = tmp_path / name / "fieldkit"
    d.mkdir(parents=True)
    (d / "proc.py").write_text(text, encoding="utf-8")
    return d.parent


def event(*rows):
    return {"at": 0.1, "pid": rows[0]["pid"], "chain": list(rows)}


def test_an_old_copy_is_named_with_the_highest_fieldkit_program(tmp_path):
    old = copy(tmp_path, "old", "DETACHED_PROCESS = 8\n")
    ev = event(prog(9, "python -m fieldkit sync --help", old), prog(5, "python fieldkit.exe cards check", old), prog(2, "bash"))
    r = flash.diagnose([ev] * 3)
    assert [(x["id"], x["pid"], x["windows"]) for x in r] == [("old-fieldkit-copy", 5, 3)]
    assert str(old) in r[0]["command"]


def test_a_current_copy_is_never_called_old(tmp_path):
    new = copy(tmp_path, "new", "def _shared_console(): ...\ndef windowless_flags(): ...\n")
    r = flash.diagnose([event(prog(9, "python -m fieldkit x", new))] * 3)
    assert r[0]["id"] == "raw-start-in-fieldkit" and "--scan-repo" in r[0]["command"]


def test_a_copy_whose_job_steps_are_not_hidden_is_named(tmp_path):
    mid = copy(tmp_path, "mid", "def _shared_console(): ...\n")
    r = flash.diagnose([event(prog(9, "python -c spin"), prog(7, "python -m fieldkit run", mid))])
    assert r[0]["id"] == "contained-step-without-a-console" and str(mid) in r[0]["command"]


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("CI"), reason="opens a real window: never on a person's screen")
@pytest.mark.opens_window("the proof that the guard of the test run sees one")
def test_the_guard_of_the_test_run_sees_a_window(windows_opened, windows_of_others):
    before, there = len(windows_opened()), flash.visible()
    raw = "import subprocess, sys; subprocess.run([sys.executable, '-c', 'import time; time.sleep(60)'])"
    p = subprocess.Popen([sys.executable, "-c", raw], creationflags=0x00000008, stdin=subprocess.DEVNULL)   # DETACHED_PROCESS
    try:
        end = time.monotonic() + 30
        while time.monotonic() < end and len(windows_opened()) == before:
            time.sleep(0.1)
        now, below = flash.visible(), [c.pid for c in psutil.Process(p.pid).children(recursive=True)]
    finally:
        proc.kill_tree(p.pid)
        p.wait(30)
    assert len(windows_opened()) > before, {"there before": there, "now": now, "started": [p.pid, *below], "others": windows_of_others()}


@pytest.mark.parametrize("why", [OSError(299, "only part of the memory was read"), psutil.AccessDenied(5)])
def test_a_program_that_is_just_being_born_still_has_its_parents(monkeypatch, why):
    """2026-12-24, main red: the details of a newborn could not be read, its chain was empty, its window 'somebody else's'."""
    import contextlib

    class P:
        def __init__(self, pid, parent=None, ok=True):
            self.pid, self._parent, self._ok = pid, parent, ok

        def oneshot(self):
            return contextlib.nullcontext()

        def name(self):
            return "python.exe"

        def cmdline(self):
            if not self._ok:
                raise why
            return ["python"]

        def cwd(self):
            return "C:/x"

        def parent(self):
            return self._parent
    monkeypatch.setattr(psutil, "Process", lambda pid: P(9, P(1), ok=False))
    assert [r["pid"] for r in flash.chain(9)] == [9, 1]
    g = flash.Guard(1, lambda pid: None)
    g._window({"pid": 9, "chain": flash.chain(9)})
    g._window({"pid": 8, "chain": []})
    assert len(g.events) == 1 and [e["pid"] for e in g.others] == [8]


def test_a_window_that_windows_terminal_took_over_belongs_to_the_program_that_opened_it(monkeypatch):
    """2026-12-24: the window of a test was owned by an OpenConsole below svchost; the test was called innocent."""
    import contextlib
    table = {6: ("conhost.exe", "conhost.exe 0x4", 740, 90.0), 740: ("svchost.exe", "svchost.exe -k Dcom", None, 1.0), 50: ("OpenConsole.exe", "OpenConsole.exe -Embedding", 740, 100.0),
             7: ("python.exe", "python -m pytest", None, 2.0), 8: ("python.exe", "python -c raw", 7, 99.0),
             9: ("conhost.exe", "conhost.exe 0x4", 8, 99.5), 10: ("conhost.exe", "conhost.exe 0x4", 740, 60.0),
             11: ("conhost.exe", "conhost.exe 0x4", 740, 98.0), 12: ("conhost.exe", "conhost.exe 0x4", 740, 100.4),
             13: ("conhost.exe", "conhost.exe 0x4", 740, None), 60: ("OpenConsole.exe", "OpenConsole.exe --headless", 740, 100.0)}

    class P:
        def __init__(self, pid):
            self.pid, self.row = pid, table[pid]
            self.info = {"name": self.row[0]}

        def oneshot(self):
            return contextlib.nullcontext()

        def name(self):
            return self.row[0]

        def cmdline(self):
            return self.row[1].split()

        def cwd(self):
            return ""

        def ppid(self):
            return self.row[2]

        def parent(self):
            return P(self.row[2]) if self.row[2] else None

        def create_time(self):
            if self.row[3] is None:
                raise psutil.NoSuchProcess(self.pid)
            return self.row[3]
    monkeypatch.setattr(psutil, "Process", P)
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: [P(n) for n in table])
    assert [r["pid"] for r in flash.chain(50)] == [8, 7]
    assert [r["pid"] for r in flash.chain(60)] == [60, 740]           # a terminal that a person opened stays itself
    for n in (6, 9, 11):
        del table[n]
    assert [r["pid"] for r in flash.chain(50)] == [50, 740]           # nobody fits: no program is blamed


@pytest.mark.skipif(sys.platform != "win32", reason="there are windows to look at only on Windows")
def test_looking_a_hundred_times_leaves_nothing_behind():
    """2026-12-24: 5 KB of garbage a look; the memory test of another file failed while the guard watched."""
    import gc
    from memhelp import peak
    flash.visible()
    was = gc.isenabled()
    gc.disable()
    try:
        got = peak(lambda: [flash.visible() for _ in range(100)], 100_000)
    finally:
        if was:
            gc.enable()
    assert got < 100_000, got


def test_a_copy_that_cannot_be_read_is_never_called_old():
    assert flash.diagnose([event(prog(9, "python -m fieldkit x"))] * 3)[0]["id"] == "raw-start-in-fieldkit"


def test_a_loop_is_named_only_when_there_are_many_windows():
    few = [event(prog(i, "tool.exe file")) for i in range(5)]
    many = [event(prog(i, "tool.exe file")) for i in range(25)]
    assert {x["id"] for x in flash.diagnose(few)} == {"unknown"}
    assert {x["id"] for x in flash.diagnose(many)} == {"one-program-per-file"}


def test_an_unknown_cause_says_where_to_write_it_down():
    r = flash.diagnose([event(prog(4, "other.exe"))])
    assert r[0]["id"] == "unknown" and "window_causes.yaml" in r[0]["fix"]


def test_every_cause_has_its_repair():
    for c in flash.causes():
        assert all(c.get(k) for k in ("id", "match", "cause", "now", "fix", "command", "seen")), c["id"]


def test_watch_counts_a_window_once_and_not_the_ones_already_open():
    frames = iter([{1: 10}, {1: 10}, {1: 10, 2: 20}, {1: 10, 2: 20}, {1: 10}, {1: 10, 3: 30}])
    t = iter(range(100))
    ev = flash.watch(5, see=lambda: next(frames, {1: 10}), behind=lambda pid: [], clock=lambda: next(t) / 2, sleep=lambda s: None)
    assert [e["pid"] for e in ev] == [20, 30]


def test_the_guard_stops_its_own_program_at_the_third_window_and_ignores_others():
    halted, done = [], threading.Event()

    def watcher(secs, stop, on_window):
        for _ in range(5):
            on_window(event(prog(7, "x"), prog(99, "somebody else")))
        for _ in range(4):
            on_window(event(prog(8, "x"), prog(50, "ours")))
        done.set()
    with flash.Guard(50, halted.append, watcher=watcher) as g:
        done.wait(5)
    assert halted == [50] and g.halted and len(g.events) == 4


def test_two_windows_are_not_a_problem_and_three_are(monkeypatch, capsys):
    monkeypatch.setattr(flash.sys, "platform", "win32")
    ev = event(prog(9, "python -m fieldkit x"))
    assert flash.main(1, as_json=True, watcher=lambda s: [ev] * 2) == 0
    assert json.loads(capsys.readouterr().out)["windows"] == 2
    assert flash.main(1, watcher=lambda s: [ev] * 3) == 1
    out = capsys.readouterr().out
    assert "cause:" in out and "fix:" in out and "PID 9" in out


def test_off_windows_there_is_nothing_to_watch(monkeypatch, capsys):
    monkeypatch.setattr(flash.sys, "platform", "linux")
    assert flash.visible() == {} and flash.main(1) == 0


def test_the_watch_keeps_the_real_ctypes_when_a_test_fakes_it(monkeypatch):
    """G19.218 (2026-12-29): an earlier test put a fake ctypes in sys.modules; the window watch, first called under it,
    kept the fake and overflowed the stack in the test worker. The watch must hold the real module from its import."""
    import ctypes as real
    assert flash.ctypes is real
    monkeypatch.setitem(sys.modules, "ctypes", object())      # a fake that answers nothing useful
    assert flash.ctypes is real


@pytest.mark.skipif(sys.platform != "win32", reason="the window watch reads user32 only on Windows")
def test_the_user32_handles_are_made_from_the_real_ctypes_after_a_fake(monkeypatch):
    import ctypes as real
    flash._user32.cache_clear()
    monkeypatch.setitem(sys.modules, "ctypes", object())
    u, cb_t, ctypes_used, w = flash._user32()
    assert ctypes_used is real
    flash._user32.cache_clear()
