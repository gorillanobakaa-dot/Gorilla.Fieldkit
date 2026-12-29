"""A file somebody left open never stops the work (plan row G17.51). Real child processes hold real files; nothing
of the laptop's own programs is touched."""
import json
import os
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest
import yaml

from fieldkit.core import heldfile

WIN = sys.platform == "win32"

HOLDER = textwrap.dedent('''
    import sys, time, ctypes
    path = sys.argv[1]
    if sys.platform == "win32":      # share read only: nobody can replace, write or delete it
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = ctypes.c_void_p
        h = k.CreateFileW(path, 0x80000000, 1, None, 3, 0, None)
        assert h not in (None, ctypes.c_void_p(-1).value)
    else:
        f = open(path, "rb")
    print("ready", flush=True)
    time.sleep(120)
''')

WINDOW = textwrap.dedent('''
    import sys, os, ctypes, tkinter
    path, dirty = sys.argv[1], sys.argv[2] == "dirty"
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.CreateFileW(path, 0x80000000, 1, None, 3, 0, None)
    root = tkinter.Tk(); root.title(os.path.basename(path) + " - reader")
    t = tkinter.Text(root); t.pack(); t.insert("1.0", "unsaved words")
    def close():
        if dirty:
            return                       # "unsaved text": the program asks, nobody answers
        k.CloseHandle(h); root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(100, lambda: print("ready", flush=True))
    root.mainloop()
''')


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HELD_LOG", str(tmp_path / "log.jsonl"))
    monkeypatch.setenv("FIELDKIT_HELD_ALLOW", "python,pythonw")


def _child(tmp_path, code, *args):
    script = tmp_path / "child.py"
    script.write_text(code)
    p = subprocess.Popen([sys.executable, str(script), *map(str, args)], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "ready"
    return p


def _pair(tmp_path):
    target = tmp_path / "ROADMAP.md"
    target.write_text("old")
    tmp = tmp_path / "ROADMAP.md.tmp"
    tmp.write_text("new")
    return tmp, target


def test_free_file_is_replaced_as_usual(tmp_path):
    tmp, target = _pair(tmp_path)
    assert heldfile.replace(tmp, target) == "replaced"
    assert target.read_text() == "new"


@pytest.mark.skipif(WIN, reason="Linux and macOS replace a file a program has open")
def test_open_file_is_replaced_without_closing_anything(tmp_path):
    tmp, target = _pair(tmp_path)
    p = _child(tmp_path, HOLDER, target)
    try:
        assert heldfile.replace(tmp, target) == "replaced"
        assert target.read_text() == "new" and p.poll() is None
    finally:
        p.kill()


@pytest.mark.skipif(not WIN, reason="only Windows refuses the replace")
def test_held_file_without_window_is_parked_with_backup(tmp_path):
    tmp, target = _pair(tmp_path)
    p = _child(tmp_path, HOLDER, target)
    try:
        assert heldfile.replace(tmp, target, wait_s=1) == "parked"
        assert target.read_text() == "old" and p.poll() is None            # holder untouched, nothing forced
        assert (tmp_path / "ROADMAP.md.new").read_text() == "new"
        assert list(tmp_path.glob("ROADMAP.md.bak-*"))
    finally:
        p.kill()
        p.wait()
    assert heldfile.settle(target) is True                                 # free now: .new takes its place
    assert target.read_text() == "new" and not (tmp_path / "ROADMAP.md.new").exists()


@pytest.mark.skipif(not WIN, reason="window close is the Windows path here")
def test_window_with_unsaved_text_is_never_forced(tmp_path):
    pytest.importorskip("tkinter")
    tmp, target = _pair(tmp_path)
    p = _child(tmp_path, WINDOW, target, "dirty")
    try:
        assert heldfile.replace(tmp, target, wait_s=2) == "parked"
        assert p.poll() is None and target.read_text() == "old"           # the unsaved window is still alive
    finally:
        p.kill()
        p.wait()                                                          # else the leak guard sees it still ending


@pytest.mark.skipif(not WIN, reason="window close is the Windows path here")
def test_window_without_unsaved_text_is_closed_politely(tmp_path):
    pytest.importorskip("tkinter")
    tmp, target = _pair(tmp_path)
    p = _child(tmp_path, WINDOW, target, "clean")
    try:
        assert heldfile.replace(tmp, target, reopen=False) == "closed"
        assert target.read_text() == "new"
        p.wait(timeout=10)
    finally:
        p.kill()
    assert "closed" in (tmp_path / "log.jsonl").read_text()


def test_protected_program_is_never_a_candidate(tmp_path, monkeypatch):
    monkeypatch.delenv("FIELDKIT_HELD_ALLOW")
    f = tmp_path / "x.txt"
    f.write_text("a")
    p = _child(tmp_path, HOLDER, f)
    try:
        assert heldfile._holders(f) == []                                 # python is on the never list
    finally:
        p.kill()


def test_in_place_keeps_the_same_file(tmp_path):
    tmp, target = _pair(tmp_path)
    tmp.write_text("n")
    assert heldfile.in_place(tmp, target) and target.read_text() == "n" and not tmp.exists()


def test_new_text_supersedes_a_parked_one(tmp_path):
    tmp, target = _pair(tmp_path)
    (tmp_path / "ROADMAP.md.new").write_text("stale")
    heldfile.replace(tmp, target)
    assert not (tmp_path / "ROADMAP.md.new").exists()


def test_free_list_and_missing_file(tmp_path):
    assert heldfile.main(["list"]) == 0
    assert heldfile.main([str(tmp_path / "nope")]) == 1


def test_a_missing_tmp_is_a_real_error_not_a_held_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        heldfile.replace(tmp_path / "gone", tmp_path / "t")


def test_roadmap_writer_uses_heldfile():
    from pathlib import Path
    root = Path(heldfile.__file__).parents[1]
    assert "heldfile.replace" in (root / "roadmap" / "core.py").read_text(encoding="utf-8")


def test_in_place_shorter_text_leaves_no_old_tail(tmp_path):
    tmp, target = _pair(tmp_path)
    target.write_text("old old old old")
    tmp.write_text("new")
    assert heldfile.in_place(tmp, target)
    assert target.read_text().strip() == "new"


def test_a_held_file_that_may_not_become_shorter_is_filled_with_empty_lines(tmp_path, monkeypatch):
    """Windows refuses the cut while a reader has the file: the old end must not stay behind the new text."""
    import io

    class NoCut(io.FileIO):
        def truncate(self, size=None):
            raise PermissionError(13, "held")
    tmp, target = _pair(tmp_path)
    target.write_bytes(b"old old old old")
    tmp.write_bytes(b"new")
    monkeypatch.setattr(heldfile, "open", lambda path, mode: NoCut(path, "r+"), raising=False)
    assert heldfile.in_place(tmp, target)
    monkeypatch.undo()
    assert target.read_bytes() == b"new" + b"\n" * 12


def test_a_reader_that_is_gone_in_a_moment_is_waited_for(tmp_path, monkeypatch):
    """Nothing is written in place under another program that only looked at the file for a moment."""
    tmp, target = _pair(tmp_path)
    real, asked = heldfile.os.replace, []

    def busy_twice(a, b):
        asked.append(1)
        if len(asked) < 3:
            raise PermissionError(13, "held")
        real(a, b)
    monkeypatch.setattr(heldfile.os, "replace", busy_twice)
    monkeypatch.setattr(heldfile, "in_place", lambda *a: (_ for _ in ()).throw(AssertionError("written in place")))
    assert heldfile.replace(tmp, target) == "replaced" and len(asked) == 3


def test_a_refusal_without_a_windows_number_is_a_held_file(tmp_path, monkeypatch):
    tmp, target = _pair(tmp_path)

    def held(*a):
        raise PermissionError(5, "Access is denied")
    monkeypatch.setattr(heldfile.os, "replace", held)
    monkeypatch.setattr(heldfile.time, "sleep", lambda s: None)
    assert heldfile.replace(tmp, target) == "in-place"


def test_g18_10_quiet_replace_never_looks_for_a_program(tmp_path, monkeypatch):
    """L69: the hook-path form replaces a free file, and parks a held one without touching holders or windows."""
    tmp, target = _pair(tmp_path)
    assert heldfile.replace_quiet(tmp, target) == "replaced" and target.read_text() == "new"

    def boom(*a, **k):
        raise AssertionError("a program was looked for")
    monkeypatch.setattr(heldfile, "_holders", boom)
    monkeypatch.setattr(heldfile, "_close_windows", boom)
    monkeypatch.setattr(heldfile, "_reopen", boom)
    tmp, target = _pair(tmp_path)
    monkeypatch.setattr(heldfile, "_try_replace", lambda *a, **k: False)
    monkeypatch.setattr(heldfile, "in_place", lambda *a, **k: False)
    assert heldfile.replace_quiet(tmp, target) == "parked"
    assert (tmp_path / "ROADMAP.md.new").read_text() == "new" and target.read_text() == "old"


# ---- second read, 2026-12-22: four faults of the first version ------------------------------------------------------
def _parked(monkeypatch, said):
    """A held file nobody can free, on every system: no replace, no write in place, no window."""
    monkeypatch.setattr(heldfile, "_try_replace", lambda *a, **k: False)
    monkeypatch.setattr(heldfile, "in_place", lambda *a: False)
    monkeypatch.setattr(heldfile, "_holders", lambda t: [])
    monkeypatch.setattr(heldfile, "_say", said.append)


def test_linux_closes_only_a_window_of_the_holder(tmp_path):
    listing = ("0x01  0 4242   vaio ROADMAP.md - reader\n"
               "0x02  0 77     vaio owner@vaio: less ROADMAP.md\n"          # a terminal showing the same name
               "0x03  0 4242   vaio notes.txt - reader\n"                   # the holder's other window
               "0x04  0 not-a-number\n")
    assert heldfile._x_windows(listing, {4242}, "roadmap.md") == ["0x01"]
    ran = []

    def run(argv, **kw):
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 0, listing, "")
    still, asked = heldfile._close_windows(tmp_path / "ROADMAP.md", [(4242, "reader", "/usr/bin/reader")],
                                           platform="linux", run=run, which=lambda n: "/usr/bin/wmctrl")
    assert asked and ran == [["wmctrl", "-lp"], ["wmctrl", "-i", "-c", "0x01"]]      # by number, never by name
    ran.clear()
    still, asked = heldfile._close_windows(tmp_path / "ROADMAP.md", [(9, "reader", "")], platform="linux", run=run,
                                           which=lambda n: "/usr/bin/wmctrl")
    assert not asked and ran == [["wmctrl", "-lp"]]                         # the holder shows no window: nothing closed


def test_the_same_text_is_backed_up_once_and_said_once(tmp_path, monkeypatch):
    import json
    import os
    said = []
    _parked(monkeypatch, said)
    tmp, target = _pair(tmp_path)
    for text in ("new 1", "new 2", "new 3"):                                # three runs while the file stays open
        tmp.write_text(text)
        assert heldfile.replace(tmp, target) == "parked"
    assert len(list(tmp_path.glob("ROADMAP.md.bak-*"))) == 1 and len(said) == 1
    assert (tmp_path / "ROADMAP.md.new").read_text() == "new 3"            # the newest text waits
    rows = [json.loads(x) for x in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert [r["event"] for r in rows] == ["parked"]
    target.write_text("the person saved other words")                       # another text: it gets its own copy
    os.utime(target, (1_700_000_000, 1_700_000_000))
    tmp.write_text("new 4")
    assert heldfile.replace(tmp, target) == "parked"
    assert len({b.read_text() for b in tmp_path.glob("ROADMAP.md.bak-*")}) == 2


def test_a_program_whose_owner_cannot_be_read_is_never_a_candidate(tmp_path, monkeypatch):
    from fieldkit import observe
    monkeypatch.setattr(observe, "ask", lambda *a, **k: [{"pid": 2 ** 31 - 7, "name": "reader.exe"}])   # no such process
    assert heldfile._holders(tmp_path / "x.txt") == []


def test_a_read_only_file_is_called_read_only(tmp_path, monkeypatch):
    said = []
    _parked(monkeypatch, said)
    tmp, target = _pair(tmp_path)
    monkeypatch.setattr(heldfile.os, "access", lambda p, mode: False)
    with pytest.raises(PermissionError, match="read-only"):
        heldfile.replace(tmp, target)
    assert not said and not list(tmp_path.glob("ROADMAP.md.*new")) and not list(tmp_path.glob("ROADMAP.md.bak-*"))


def test_the_temporary_files_of_programs_that_are_gone_are_taken_away(tmp_path):
    """2026-12-24: 93 half-written copies of one list, 1.7 GB, none of them ever read again."""
    now = 1_000_000.0
    files = {"gone.11.tmp": 9999, "gone.11.22.tmp": 9999, "reused.12.tmp": 9999, "live.13.tmp": 9999, "young.11.tmp": 60,
             "nobody.tmp": 9999, "notes.json": 9999}
    (tmp_path / "deep").mkdir()
    for name, age in files.items():
        (tmp_path / "deep" / name).write_text("xx", encoding="utf-8")
        os.utime(tmp_path / "deep" / name, (now - age, now - age))
    far = tmp_path / "a" / "b" / "c" / "d"
    far.mkdir(parents=True)
    (far / "gone.11.tmp").write_text("xx", encoding="utf-8")
    os.utime(far / "gone.11.tmp", (0, 0))
    born = {12: now - 10, 13: now - 20000}.get
    assert heldfile.sweep_half_written([tmp_path, tmp_path / "none"], now, born) == (3, 6)
    assert sorted(p.name for p in (tmp_path / "deep").iterdir()) == ["live.13.tmp", "nobody.tmp", "notes.json", "young.11.tmp"]
    assert (far / "gone.11.tmp").exists()                      # job folders deep down are not walked every day


def test_the_keeper_does_it_once_a_day():
    from fieldkit.lifecycle import keeper
    port = SimpleNamespace(half_written=lambda: (3, 5_000_000))
    st = {}
    assert yaml.safe_load(keeper.DATA.read_text(encoding="utf-8"))["rules"]["half_written"]["enabled"]
    assert "3 temporary file(s)" in keeper.RULES["half_written"](port, {}, st, {"now": 100_000.0})[0]["what"]
    assert keeper.RULES["half_written"](port, {}, st, {"now": 100_000.0 + 3600}) == []
    assert keeper.RULES["half_written"](port, {}, st, {"now": 100_000.0 + 24 * 3600})


def test_the_state_files_of_jobs_and_sends_are_written_while_a_program_reads_them(tmp_path):
    """G17.51: `os.replace` on a file another program reads fails on Windows; the life sign of a program and the record
    of a send stopped their caller there. A second program holds each real file, on the three systems."""
    from fieldkit.core import liveness
    from fieldkit.method import shipjob
    hold = "import sys; f = open(sys.argv[1]); print('ready', flush=True); sys.stdin.read()"
    for save, name in ((liveness._wj, "beat.json"), (shipjob.save, "send.json")):
        target = tmp_path / name
        target.write_text("{}", encoding="utf-8")
        reader = subprocess.Popen([sys.executable, "-c", hold, str(target)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            reader.stdout.readline()
            save(target, {"n": 1})
            assert json.loads(target.read_text(encoding="utf-8")) == {"n": 1}
        finally:
            reader.communicate()
    assert not list(tmp_path.glob("*.tmp"))


def test_g19_317_the_next_run_moves_the_new_file_in_place(tmp_path):
    target = tmp_path / "LIST.md"
    target.write_text("old")
    (tmp_path / "LIST.md.new").write_text("new")
    heldfile._note("parked", target, program="x")
    assert (tmp_path / "LIST.md.new").exists()          # the case is there
    assert heldfile.settle_parked() == 1
    assert target.read_text() == "new" and not (tmp_path / "LIST.md.new").exists()
    assert '"settled"' in (tmp_path / "log.jsonl").read_text()


def test_g19_276_a_held_build_starts_when_the_governor_is_up(tmp_path, monkeypatch):
    from fieldkit.lifecycle import keeper
    from fieldkit.thermal import buildguard
    rec = tmp_path / "b.json"
    rec.write_text("{}", encoding="utf-8")
    started = []
    monkeypatch.setattr(keeper, "detached", lambda argv, cwd: started.append((argv, cwd)) or 7)
    ready = [{"label": "b", "argv": ["x", "y"], "cwd": str(tmp_path), "path": str(rec)}]
    down = SimpleNamespace(held_builds=lambda: [])
    up = SimpleNamespace(held_builds=lambda: ready)
    assert keeper.RULES["held_builds"](down, {}, {}, {"now": 1.0}) == [] and not started
    acts = keeper.RULES["held_builds"](up, {}, {}, {"now": 1.0})
    assert started == [(["x", "y"], str(tmp_path))] and not rec.exists() and "started" in acts[0]["what"]
    assert yaml.safe_load(keeper.DATA.read_text(encoding="utf-8"))["rules"]["held_builds"]["enabled"]
    assert buildguard.ready(home=tmp_path, refusal_fn=lambda: "hot") == []


def test_g19_497_a_window_is_sent_the_close_message_and_never_destroyed_on_any_system(monkeypatch, tmp_path):
    """The proofs run on main went red on 2026-12-28 12:19: the row "a window is asked politely, never destroyed"
    SURVIVED, because the only tests of that line need Windows, tkinter and a real desktop. This one needs none."""
    import ctypes
    calls = []

    class User32:
        def PostMessageW(self, h, msg, w, l):
            calls.append(("post", h, msg))

        def DestroyWindow(self, h):
            calls.append(("destroy", h))

        def IsWindow(self, h):
            return 0

    monkeypatch.setattr(ctypes, "WinDLL", lambda name: User32(), raising=False)
    monkeypatch.setattr(heldfile, "_win_windows", lambda pids, needle: [77, 78])
    still_open, found = heldfile._close_windows(tmp_path / "notes.txt", [(2_000_000_001, "notepad.exe", "C:/x/notepad.exe")], platform="win32")
    assert found and not still_open()
    assert calls == [("post", 77, 0x0010), ("post", 78, 0x0010)]          # WM_CLOSE to each window, nothing else


def _held_replace(monkeypatch):
    """Every os.replace is refused as a held file (a reader has it open); nothing else is changed."""
    def held(*a):
        raise PermissionError(13, "held")
    monkeypatch.setattr(heldfile.os, "replace", held)
    monkeypatch.setattr(heldfile.time, "sleep", lambda s: None)


def test_g19_538_a_life_sign_is_written_while_another_program_reads_it(tmp_path, monkeypatch):
    from fieldkit.core import liveness
    target = tmp_path / "run.json"
    target.write_text(json.dumps({"old": 1}), encoding="utf-8")
    _held_replace(monkeypatch)
    liveness._wj(target, {"new": 2})                 # a bare os.replace here raises PermissionError
    assert json.loads(target.read_text(encoding="utf-8")) == {"new": 2}


def test_g19_538_a_job_record_is_sent_while_another_program_reads_it(tmp_path, monkeypatch):
    from fieldkit.method import shipjob
    target = tmp_path / "job.json"
    target.write_text(json.dumps({"old": 1}), encoding="utf-8")
    _held_replace(monkeypatch)
    shipjob.save(target, {"new": 2})
    assert json.loads(target.read_text(encoding="utf-8").strip()) == {"new": 2}
