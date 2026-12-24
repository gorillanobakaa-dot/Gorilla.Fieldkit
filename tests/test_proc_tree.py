"""One way to stop a program with everything below it: a child is never older than its own parent (2026-12-24)."""
import subprocess
import sys
from pathlib import Path

import psutil

from fieldkit import proc

ROOT = Path(__file__).resolve().parent.parent
TABLE = {10: (1, 100.0), 11: (10, 200.0), 12: (11, 210.0), 20: (11, 150.0), 21: (20, 160.0)}   # pid: (parent, born)


class Fake:
    """Five programs, with the two rules of psutil.Process.children: the age of the program asked, and no other."""
    ended = []

    def __init__(self, pid):
        if pid not in TABLE:
            raise psutil.NoSuchProcess(pid)
        self.pid = pid

    def __eq__(self, other):
        return self.pid == other.pid

    def children(self, recursive=False):
        out, look = [], [self.pid]
        while look:
            new = [p for p, (up, born) in TABLE.items() if up in look and born >= TABLE[self.pid][1]]
            out += new
            look = new if recursive else []
        return [Fake(p) for p in out]

    def kill(self):
        Fake.ended.append(self.pid)


def test_the_desktop_that_names_a_used_again_number_is_not_in_the_tree(monkeypatch):
    # 20 is Explorer: younger than the job (10), older than the program (11) that got its parent's old number
    monkeypatch.setattr(psutil, "Process", Fake)
    monkeypatch.setattr(Fake, "ended", [])
    assert 20 in [p.pid for p in Fake(10).children(recursive=True)]                   # the way that took it along
    assert [p.pid for p in proc.tree(10)] == [10, 11, 12]
    assert proc.kill_tree(10) == 0 and Fake.ended == [12, 11, 10]                     # the children first
    assert proc.tree(99) == [] and proc.kill_tree(99) == 0


def test_a_real_program_and_its_child_are_both_stopped():
    child = "import time; time.sleep(600)"
    p = subprocess.Popen([sys.executable, "-c", "import subprocess, sys\n"
                          f"c = subprocess.Popen([sys.executable, '-c', {child!r}])\nprint(c.pid, flush=True)\nc.wait()"],
                         stdout=subprocess.PIPE, text=True)
    kid = psutil.Process(int(p.stdout.readline()))
    assert proc.kill_tree(p.pid) == 0
    p.wait()
    psutil.wait_procs([kid])
    assert not kid.is_running()


def test_no_other_place_lets_windows_choose_the_children():
    found = [f.relative_to(ROOT).as_posix() for f in (ROOT / "fieldkit").rglob("*.py")
             if '"taskkill"' in (text := f.read_text(encoding="utf-8")) and '"/T"' in text]
    assert found == []
