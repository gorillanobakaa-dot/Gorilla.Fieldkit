"""One way to stop a program with everything below it: a child is never older than its own parent (2026-12-24)."""
import subprocess
import sys
import threading
from pathlib import Path

import psutil

from fieldkit import proc
from fieldkit.core import liveness, lowprio, termreset
from fieldkit.hog import registry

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


def test_a_pause_for_heat_and_a_stop_leave_the_desktop_alone(monkeypatch):
    """The two other places that act on a program's children: the heat pause freezes them, the liveness stop ends them."""
    done = []
    monkeypatch.setattr(psutil, "Process", Fake)
    for what in ("suspend", "resume", "kill"):
        monkeypatch.setattr(Fake, what, lambda self, what=what: done.append((what, self.pid)), raising=False)
    monkeypatch.setattr(Fake, "ppid", lambda self: 1, raising=False)
    asked = threading.Event()
    stop, t = lowprio.watch_child(10, every_s=0.01, say=lambda s: asked.set(), gate=lambda label: "hot")
    assert asked.wait(60)
    stop.set()
    t.join(20)
    assert done == [(w, n) for w in ("suspend", "resume") for n in (10, 11, 12)]
    done.clear()
    monkeypatch.setattr(liveness, "_foreign", lambda p: False)
    monkeypatch.setattr(termreset, "capture", lambda pid: None)
    monkeypatch.setattr(termreset, "restore", lambda where, survivors: None)
    assert liveness.stop_pid(10, 100.0, same=lambda pid, ct: True)[0] and done == [("kill", 11), ("kill", 12), ("kill", 10)]


def test_what_the_watcher_writes_down_as_a_sessions_is_its_own(monkeypatch):
    monkeypatch.setattr(psutil, "Process", Fake)
    monkeypatch.setattr(registry, "_walk_due", lambda *a: True)
    monkeypatch.setattr(registry, "_cls", lambda p, classes: "x")
    monkeypatch.setattr(registry, "entry", lambda p, *a, **k: p.pid)
    assert registry._tree_found(Fake(10), "s", None, 0, {}, 0, {}) == [12]             # 11 is the session's own shell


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


class Browser:
    """One running program as psutil lists it."""
    def __init__(self, pid, name, args):
        self.pid, self.info, self.args = pid, {"name": name}, args

    def cmdline(self):
        if self.args is None:
            raise psutil.AccessDenied(self.pid)
        return self.args


def test_a_check_closes_the_browser_it_opened_and_no_other(monkeypatch, tmp_path):
    """2026-12-24 (audit): three checks ended every firefox.exe, the person's open windows and unsaved work with them."""
    mine, closed = str(tmp_path / "verify_1"), []
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [
        Browser(1, "firefox.exe", ["firefox.exe"]), Browser(2, "firefox.exe", ["firefox.exe", "-profile", mine]),
        Browser(3, "firefox.exe", ["firefox.exe", "-profile", mine + "0"]), Browser(4, "firefox.exe", None),
        Browser(5, "python.exe", ["python", "check.py", "--profile", mine])])
    monkeypatch.setattr(proc, "kill_tree", closed.append)
    assert proc.stop_using(mine) == 1 and closed == [2]


def test_no_script_ends_a_browser_or_a_hub_by_its_name():
    import re
    by_name = re.compile(r"Get-Process (firefox|hub)\b[^\n;|]*\|\s*(ForEach-Object \{ )?Stop-Process")
    by_image = re.compile(r"""taskkill[^\n]*/IM["', ]""")
    kits = ROOT / "fieldkit" / "kits"
    found = [f.name for f in kits.rglob("*") if f.suffix in (".py", ".ps1")
             and any(rx.search(re.sub(r'"\s*\n\s*"', "", f.read_text(encoding="utf-8", errors="replace")))
                     for rx in (by_name, by_image))]
    assert found == []


def test_only_the_browser_of_this_install_is_asked_to_close(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "fieldkit" / "kits" / "firefox_scripts"))
    import profile_prefs as pp
    monkeypatch.setattr(pp.sys, "platform", "win32")
    exes = {1: tmp_path / "ours" / "firefox.exe", 2: tmp_path / "ours2" / "firefox.exe", 3: None}
    running = []
    for pid, exe in exes.items():
        b = Browser(pid, "firefox.exe", [])
        b.info = {"exe": exe and str(exe)}
        running.append(b)
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: running)
    asked = []
    monkeypatch.setattr(pp.fkproc, "run", lambda argv, **kw: asked.append(argv))
    monkeypatch.setattr(pp.time, "sleep", lambda s: None)
    assert pp.stop_firefox(tmp_path / "ours", say=lambda t: None) is False, "it stays open: said, not forced"
    assert asked == [["taskkill", "/PID", "1"]]
    ended = []
    monkeypatch.setattr(psutil, "Process", lambda pid: type("P", (), {"terminate": lambda self: ended.append(pid)})())
    monkeypatch.setattr(pp.sys, "platform", "linux")
    assert pp.stop_firefox(tmp_path / "ours", say=lambda t: None) is False
    assert ended == [1] and len(asked) == 1, "Linux gets the polite signal, only for this install"
