"""Heat emergency items 6-10 (2026-12-11): background work runs below normal priority, children die with their window,
`privacy scan --git` reads only what changed, and a scan asks WHERE first and pauses while the computer is hot.
Each rule can fail: tests/lowprio_mutations.yaml."""
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from fieldkit.core import lowprio, privacy, settings
from fieldkit.desk import findstart

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

ROOT = Path(__file__).resolve().parent.parent


def run_py(code, **kw):
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code)], capture_output=True, text=True, cwd=ROOT,
                          timeout=60, **kw)


# --- 9: below-normal priority ---------------------------------------------------------------------------------------

def test_lower_sets_below_normal_priority():
    r = run_py("""
        import psutil, sys
        from fieldkit.core import lowprio
        ok = lowprio.lower()
        n = psutil.Process().nice()
        print(ok, n == psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else n >= 10)
    """)
    assert r.stdout.split() == ["True", "True"], r.stdout + r.stderr


def test_lower_can_be_turned_off():
    r = run_py("""
        import psutil
        from fieldkit.core import lowprio
        print(lowprio.lower(), psutil.Process().nice())
    """, env={**__import__("os").environ, "FIELDKIT_LOWPRIO": "0"})
    assert r.stdout.split()[0] == "False"


def test_background_verbs_are_lowered_and_others_are_not(monkeypatch):
    seen = []
    monkeypatch.setattr(lowprio, "lower", lambda: seen.append(1) or True)
    assert lowprio.lower_for(["privacy", "scan", "."]) is True
    assert lowprio.lower_for(["--json", "thermal", "status"]) is True
    assert lowprio.lower_for(["version"]) is False
    assert lowprio.lower_for([]) is False
    assert len(seen) == 2


def test_every_background_verb_is_in_the_data():
    for verb in ("privacy", "capture", "thermal", "size", "hookd"):
        assert verb in lowprio.verbs()


def test_the_keeper_is_a_foreman_put_at_normal_priority_and_never_lowered(monkeypatch):
    """2026-12-23: the Windows timer starts the keeper below normal with LOW disk priority and its jobs run at normal,
    so the program that hands out the work stood in the disk queue behind its workers: a pass took 12-22 minutes."""
    calls = []
    monkeypatch.setattr(lowprio, "foreman", lambda: calls.append("foreman") or True)
    monkeypatch.setattr(lowprio, "lower", lambda: calls.append("lower") or True)
    assert lowprio.lower_for(["keeper", "tick", "--scheduled"]) is False
    assert calls == ["foreman"] and "keeper" not in lowprio.verbs()


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows timer lowers the disk priority; a Linux unit says Nice=10 only")
def test_a_foreman_started_as_the_windows_timer_starts_it_ends_at_normal_processor_and_disk_priority():
    r = run_py("""
        import psutil
        from fieldkit.core import lowprio
        me = psutil.Process()
        me.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS); me.ionice(psutil.IOPRIO_LOW)      # task priority 7
        print(lowprio.foreman(), me.nice() == psutil.NORMAL_PRIORITY_CLASS, int(me.ionice()) == int(psutil.IOPRIO_NORMAL))
    """)
    assert r.stdout.split() == ["True", "True", "True"], r.stdout + r.stderr


def test_cli_lowers_before_it_runs(monkeypatch):
    """cli._main calls lower_for with the command line, so a new verb in lowprio.yaml is enough."""
    from fieldkit import cli
    seen = []
    monkeypatch.setattr(lowprio, "lower_for", lambda args: seen.append(list(args)) or False)
    monkeypatch.setattr(lowprio, "kill_on_close", lambda: False)
    cli._main(["--version"])
    assert seen == [["--version"]]


# --- 6: children die with their window ---------------------------------------------------------------------------

PARENT = """
    import subprocess, sys, time
    from fieldkit.core import lowprio
    ok = lowprio.kill_on_close()
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    print(ok, child.pid, flush=True)
    time.sleep(120)
"""


def alive(pid):
    import psutil
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def test_child_is_gone_within_two_seconds_of_the_parent():
    p = subprocess.Popen([sys.executable, "-c", textwrap.dedent(PARENT)], stdout=subprocess.PIPE, text=True, cwd=ROOT)
    child = None
    try:
        ok, pid = p.stdout.readline().split()
        child = int(pid)
        if ok != "True":
            pytest.skip("this process runs inside a job that forbids breakaway: no kill-on-close here")
        assert alive(child)
        p.terminate()                                  # the window closing: the parent is killed
        p.wait(10)
        end = time.monotonic() + 2
        while alive(child) and time.monotonic() < end:
            time.sleep(0.05)
        assert not alive(child), "the slow child outlived its parent by more than 2 s"
    finally:
        import psutil
        for pid in (child, p.pid):
            try:
                psutil.Process(pid).kill() if pid else None
            except psutil.Error:
                pass


@pytest.mark.skipif(sys.platform != "win32", reason="the job object is the Windows way; Linux has its own test above")
def test_the_job_is_told_to_end_its_programs_when_it_closes(monkeypatch):
    """The real test above is skipped where the test run itself sits in a job that forbids leaving (GitHub's Windows
    machines), so there nothing saw this flag go (audit of 2026-12-27). Here the system calls are made up and the
    flags the job is given are read."""
    import ctypes
    given = {}

    class Call:
        def __init__(self, name):
            self.name = name

        def __call__(self, *args):
            if self.name == "SetInformationJobObject":
                given["class"], given["flags"] = args[1], args[2]._obj.Basic.LimitFlags
            return 1

    class Kernel:
        def __getattr__(self, name):
            return self.__dict__.setdefault(name, Call(name))

    class Dlls:
        kernel32 = Kernel()

    monkeypatch.setattr(ctypes, "windll", Dlls())
    monkeypatch.setattr(lowprio, "_outer_allows_breakaway", lambda: True)
    monkeypatch.setattr(lowprio, "_job", None)
    monkeypatch.setattr(lowprio, "_active", False)
    monkeypatch.delenv("FIELDKIT_KILL_ON_CLOSE", raising=False)
    assert lowprio.kill_on_close() is True
    assert given["class"] == 9                                           # the extended limits
    assert given["flags"] & lowprio.KILL_ON_JOB_CLOSE, "closing the window must end the programs under it"
    assert given["flags"] & lowprio.BREAKAWAY_OK, "a daemon must still be able to leave the job"


def test_daemons_leave_the_job(monkeypatch):
    from fieldkit import proc
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(lowprio, "active", lambda: True)
    for flags in (proc.DETACHED_PROCESS, proc.CREATE_NEW_CONSOLE, proc.BACKGROUND):
        out = proc._prepare({"creationflags": flags})
        assert out["creationflags"] & lowprio.CREATE_BREAKAWAY_FROM_JOB, flags
    monkeypatch.setattr(lowprio, "active", lambda: False)
    monkeypatch.setattr(proc, "_counted", lambda: False)   # an earlier test of this process may count its children (G19.157)
    assert not proc._prepare({"creationflags": proc.DETACHED_PROCESS})["creationflags"] & lowprio.CREATE_BREAKAWAY_FROM_JOB
    monkeypatch.setattr(proc, "_counted", lambda: True)    # a loop that counts: its daemon leaves the count too
    assert proc._prepare({"creationflags": proc.DETACHED_PROCESS})["creationflags"] & lowprio.CREATE_BREAKAWAY_FROM_JOB


# --- 7: the privacy scan reads only what changed ----------------------------------------------------------------

@pytest.fixture
def scan(tmp_path, monkeypatch):
    state = tmp_path / "root"
    state.mkdir()
    monkeypatch.setattr(settings, "state_root", lambda root=None: state)
    monkeypatch.delenv("FIELDKIT_PRIVACY_FULL", raising=False)
    monkeypatch.setattr(lowprio, "cool_point", lambda *a, **k: False)
    repo = tmp_path / "repo"
    repo.mkdir()
    for i in range(4):
        (repo / f"f{i}.txt").write_text(f"nothing here {i}\n", encoding="utf-8")
    reads = []
    real = privacy.scan_text
    monkeypatch.setattr(privacy, "scan_text", lambda text, *a, **k: reads.append(text) or real(text, *a, **k))
    return repo, reads


def test_second_scan_reads_nothing_that_is_unchanged(scan):
    repo, reads = scan
    assert privacy.scan_path(repo, terms=["zzprivate"]) == {}
    first = len(reads)
    assert first >= 4
    assert privacy.scan_path(repo, terms=["zzprivate"]) == {}
    assert len(reads) == first, "a clean, unchanged file was read again"


def test_a_changed_file_is_read_again_and_its_finding_reported(scan):
    repo, reads = scan
    privacy.scan_path(repo, terms=["zzprivate"])
    before = len(reads)
    time.sleep(0.02)
    (repo / "f1.txt").write_text("now it says zzprivate in it\n", encoding="utf-8")
    report = privacy.scan_path(repo, terms=["zzprivate"])
    assert str(repo / "f1.txt") in report
    assert len(reads) == before + 1


def test_a_file_with_a_finding_is_never_remembered_as_clean(scan):
    repo, reads = scan
    (repo / "bad.txt").write_text("zzprivate\n", encoding="utf-8")
    for _ in range(2):
        assert str(repo / "bad.txt") in privacy.scan_path(repo, terms=["zzprivate"])


def test_new_terms_forget_every_clean_file(scan):
    repo, reads = scan
    privacy.scan_path(repo, terms=["zzprivate"])
    (repo / "f2.txt").write_text("secondterm\n", encoding="utf-8")        # clean for the first terms only
    privacy.scan_path(repo, terms=["zzprivate"])
    report = privacy.scan_path(repo, terms=["zzprivate", "secondterm"])
    assert str(repo / "f2.txt") in report


def test_full_scan_flag_reads_everything(scan, monkeypatch):
    repo, reads = scan
    privacy.scan_path(repo, terms=["zzprivate"])
    before = len(reads)
    monkeypatch.setenv("FIELDKIT_PRIVACY_FULL", "1")
    privacy.scan_path(repo, terms=["zzprivate"])
    assert len(reads) >= before + 4


def test_scan_pauses_at_a_cool_point_per_file(scan, monkeypatch):
    repo, reads = scan
    points = []
    monkeypatch.setattr(lowprio, "cool_point", lambda label="scan", **k: points.append(label) or False)
    privacy.scan_path(repo, terms=["zzprivate"])
    assert len(points) >= 4


# --- 10: pauses while hot ----------------------------------------------------------------------------------------------

def test_cool_point_waits_while_hot_and_says_so_once():
    hot = ["It starts when it is cooler: 80 degrees."] * 3 + [None]
    said, slept = [], []
    clock = iter(range(0, 1000, 10))
    out = lowprio.cool_point("size", every_s=1, say=said.append, clock=lambda: next(clock), sleep=slept.append,
                             gate=lambda label: hot.pop(0), _state={"at": -100.0})
    assert out is True and len(said) == 1 and len(slept) == 3
    assert "goes on" in said[0] and "Ctrl+C" in said[0]


def test_cool_point_costs_one_clock_read_when_nothing_is_wrong():
    calls = []
    clock = iter([1000.0, 1001.0, 1002.0])
    st = {"at": 999.0}
    assert lowprio.cool_point("x", every_s=5, clock=lambda: next(clock), gate=lambda l: calls.append(l), _state=st) is False
    assert calls == []                                                   # looked less than 5 s ago


class FakeProc:
    def __init__(self, log):
        self.log = log

    def suspend(self):
        self.log.append("suspend")

    def resume(self):
        self.log.append("resume")


def test_hot_sensor_suspends_the_scan_and_cool_resumes_it():
    log, said = [], []
    states = iter(["hot", "hot", None, None, None, None, None, None])
    stop, t = lowprio.watch_child(1, "dupes", every_s=0.01, say=said.append, tree=lambda pid: [FakeProc(log)],
                                  gate=lambda label: ("It starts when cooler." if next(states, None) else None))
    end = time.monotonic() + 3
    while "resume" not in log and time.monotonic() < end:
        time.sleep(0.02)
    stop.set()
    t.join(2)
    assert log[0] == "suspend" and "resume" in log
    assert len(said) == 1


def test_stopping_the_watch_resumes_a_paused_scan():
    log = []
    stop, t = lowprio.watch_child(1, "dupes", every_s=0.01, say=lambda s: None, tree=lambda pid: [FakeProc(log)],
                                  gate=lambda label: "hot")
    end = time.monotonic() + 3
    while "suspend" not in log and time.monotonic() < end:
        time.sleep(0.02)
    stop.set()
    t.join(20)
    assert log[-1] == "resume"


def test_size_scans_run_under_the_watch(monkeypatch):
    from fieldkit.desk import size
    assert {"dupes", "find", "hash"} <= set(size.SCAN_SUBS)
    events = []

    class P:
        pid = 2_000_000_001

        def wait(self):
            raise KeyboardInterrupt

    class Stop:
        def set(self):
            events.append("stop")

    class T:
        def join(self, timeout=None):
            events.append("join")
    monkeypatch.setattr(size.fkproc, "Popen", lambda *a, **k: P())
    monkeypatch.setattr(size.fkproc, "kill_tree", lambda pid: events.append(("kill", pid)))
    monkeypatch.setattr(lowprio, "watch_child", lambda pid, label: (Stop(), T()))
    assert size._run_scan("x.exe", ["dupes", "."]) == 130
    assert events == [("kill", 2_000_000_001), "stop", "join"], "Ctrl+C must end the scan and the watch"


# --- 10: the menu asks WHERE first --------------------------------------------------------------------------------------

@pytest.mark.parametrize("card", ["gorilla-size", "gorilla-size-find", "gorilla-size-dupes", "privacy-scan"])
def test_heavy_scan_cards_ask_where(card):
    assert findstart.starts()[card]["ask"]["paths"] == "where"
    assert "home" not in str(findstart.starts()[card].get("inputs", ""))


def test_dupes_from_the_menu_asks_for_a_place_and_starts_nothing_without_one(monkeypatch, capsys):
    from fieldkit import agent
    ran = []
    monkeypatch.setattr(agent, "run", lambda *a, **k: ran.append(a) or {"ok": True, "output": ""})
    asked = []
    code = findstart.start("tool:gorilla-size-dupes", ask=lambda q: asked.append(q) or "", at_keyboard=lambda: True)
    assert code == 0 and ran == []
    assert "Where should it look?" in asked[0]


def test_where_choices_and_the_whole_drive_is_last_with_its_warning(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    for d in ("Downloads", "Documents", "Pictures", "mine"):
        (tmp_path / d).mkdir()
    text = findstart.SAY["where"]
    assert text.index("Downloads") < text.index("Documents") < text.index("Pictures") < text.index("whole drive")
    assert "hot" in text.split("whole drive")[1]
    pick = lambda *answers: (lambda it: lambda q: next(it))(iter(answers))
    assert findstart.where(findstart.SAY, pick("1")) == str(tmp_path / "Downloads")
    assert findstart.where(findstart.SAY, pick("2")) == str(tmp_path / "Documents")
    assert findstart.where(findstart.SAY, pick("3")) == str(tmp_path / "Pictures")
    assert findstart.where(findstart.SAY, pick("4", str(tmp_path / "mine"))) == str((tmp_path / "mine").absolute())
    assert findstart.where(findstart.SAY, pick("5")) == (tmp_path.anchor or "/")
    assert findstart.where(findstart.SAY, pick("")) is None
    assert findstart.where(findstart.SAY, pick("9", "")) is None                     # not a choice: asked again


def test_an_empty_folder_answer_goes_back_and_never_means_everything():
    assert findstart.detail("folder", findstart.SAY, lambda q: "") is None


def test_a_broken_budget_never_stops_a_scan():
    def broken(label):
        raise RuntimeError("no sensor")
    assert lowprio.cool_point("x", every_s=0, gate=broken, _state={"at": -100.0}) is False


def test_a_file_that_did_not_change_is_not_even_hashed_again(tmp_path, monkeypatch):
    monkeypatch.delenv("FIELDKIT_PRIVACY_FULL", raising=False)
    (tmp_path / "a.txt").write_text("nothing here", encoding="utf-8")
    hashed, real = [], privacy._content_key
    monkeypatch.setattr(privacy, "_content_key", lambda name, data: hashed.append(name) or real(name, data))
    for _ in range(2):
        assert privacy.scan_path(tmp_path, terms=["zzprivate"]) == {}
    assert hashed == ["a.txt"]


def test_a_finding_inside_a_pdf_is_found_again_the_next_time(tmp_path, monkeypatch):
    """Its finding comes from the pages, not from the text of the file: the file must not be called clean."""
    monkeypatch.delenv("FIELDKIT_PRIVACY_FULL", raising=False)
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4 nothing in the open")
    monkeypatch.setattr(privacy, "_scan_pdf", lambda data, terms, name, **kw: {name: [{"kind": "in-the-pages"}]})
    for _ in range(2):
        assert len(privacy.scan_path(tmp_path, terms=["zzprivate"])) == 1


@pytest.mark.parametrize("verb", ["dupes", "hash", "types"])
def test_a_size_scan_runs_under_the_heat_watch(verb, monkeypatch, tmp_path):
    from fieldkit.desk import size
    exe = tmp_path / "gorilla-size.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(size, "locate", lambda: exe)
    monkeypatch.setattr(size, "_run_scan", lambda e, argv: 77)
    monkeypatch.setattr(size.fkproc, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    assert size.main([verb, str(tmp_path)]) == 77
