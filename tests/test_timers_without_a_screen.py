"""A program Windows starts on a timer has no screen: it must work, and a failing timer must be told (2026-12-22)."""
import subprocess
import sys
import types

import pytest

from fieldkit import cli
from fieldkit.lifecycle import keeper
from fieldkit.zero import schedule


def test_a_command_runs_with_no_output_at_all(monkeypatch):
    for s in ("stdin", "stdout", "stderr"):
        monkeypatch.setattr(sys, s, None)
    assert cli.main(["--version"]) in (0, None)


@pytest.mark.skipif(sys.platform != "win32", reason="pythonw.exe is a Windows program")
def test_the_real_windowless_start_ends_well():
    from fieldkit.core import nowindow
    py = nowindow.windowless(sys.executable)
    r = subprocess.run([py, "-m", "fieldkit", "--version"], creationflags=0x00000008, timeout=120)   # DETACHED_PROCESS
    assert r.returncode == 0


def test_a_fault_with_no_output_is_kept_in_a_file(monkeypatch, tmp_path):
    from fieldkit import __main__ as entry
    monkeypatch.setenv("FIELDKIT_LIVENESS_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_PLAIN_USAGE", raising=False)
    monkeypatch.setattr(sys, "stderr", None)

    def broken():
        raise RuntimeError("the timer broke here")
    monkeypatch.setattr(cli, "main", broken)
    assert entry.run() == 1
    assert "the timer broke here" in (tmp_path / "last-crash.txt").read_text(encoding="utf-8")


def _run(answers):
    def run(args, **kw):
        key = args[args.index("/TN") + 1] if "/TN" in args else "all"
        return types.SimpleNamespace(stdout=answers.get(key, ""), returncode=0)
    return run


def _row(name, code):
    return f'"PC","\\{name}","N/A","Bereit","Interactive only","1/1/2026 1:00:00 AM","{code}","N/A"\n'


def test_the_failed_windows_timers_are_found_in_any_language():
    names = {"Fieldkit keeper": "1", "Fieldkit hog watch": "0", "Fieldkit task watch": "267009",
             "Fieldkit net comms check": "3", "Fieldkit scorecard audit": "-1073741502"}
    answers = {n: _row(n, c) for n, c in names.items()}
    answers["all"] = "".join(f'"\\{n}","N/A","Bereit"\n' for n in [*names, "OneOther"])
    answers["OneOther"] = _row("OneOther", "1")
    assert schedule.failing("win32", _run(answers)) == [("Fieldkit keeper", "1"), ("Fieldkit scorecard audit", "-1073741502")]


def test_a_timer_that_is_switched_off_is_no_failure():
    xml = {"Fieldkit old": "<Triggers><Enabled>true</Enabled></Triggers><Settings>\n<Hidden>true</Hidden>\n<Enabled>false</Enabled>\n</Settings>",
           "Fieldkit keeper": "<Triggers><Enabled>false</Enabled></Triggers><Settings><Enabled>true</Enabled></Settings>"}

    def run(args, **kw):
        name = args[args.index("/TN") + 1] if "/TN" in args else ""
        out = "".join(f'"\\{n}","N/A","Bereit"\n' for n in xml) if not name else xml[name] if "/XML" in args else _row(name, "4")
        return types.SimpleNamespace(stdout=out, returncode=0)
    assert schedule.failing("win32", run) == [("Fieldkit keeper", "4")]


def test_the_failed_timers_of_macos_and_linux_are_found():
    mac = "PID\tStatus\tLabel\n-\t1\tcom.fieldkit.net\n12\t0\tcom.fieldkit.keeper\n-\t1\tcom.apple.x\n"
    assert schedule.failing("darwin", _run({"all": mac})) == [("com.fieldkit.net", "1")]
    assert schedule.failing("linux", _run({"all": "fieldkit-net.service loaded failed failed x\n"})) == [("fieldkit-net.service", "1")]


def test_a_failed_timer_is_told_once_and_forgotten_when_it_works():
    found = [("Fieldkit keeper", "1")]
    p, st, cfg = types.SimpleNamespace(timers_failing=lambda: found), {}, {"every_min": 30}

    def tick(now):
        ctx = {"now": now, "wake": []}
        return [a["what"] for a in keeper.rule_timer_failed(p, cfg, st, ctx)], [w["key"] for w in ctx["wake"]]
    acts, wake = tick(10_000)
    assert acts == ["the timer Fieldkit keeper ends with code 1"] and wake == ["timer_failed:Fieldkit keeper:1"]
    assert tick(10_300) == ([], wake), "read again only every 30 minutes; the finding stays"
    assert tick(12_000) == ([], wake), "told once"
    found.clear()
    assert tick(14_000) == ([], [])
    assert "timer_failed" in keeper.RULES and "timer_failed" in keeper.load()["rules"]


def test_every_timer_of_ours_moves_to_the_updated_copy_and_nothing_else_changes(tmp_path):
    old, new = "C:\\Work\\Fieldkit", "C:\\Work\\Fieldkit-installed"
    xml = "<Task><Principal>me</Principal><Arguments>-m fieldkit thermal ensure</Arguments><WorkingDirectory>{}</WorkingDirectory></Task>"
    calls = []

    def run(args, **kw):
        out = ""
        if "/XML" in args and "/Query" in args:
            out = xml.format({"Fieldkit thermal keeper": old, "Fieldkit keeper": new}.get(args[3], "C:\\Other"))
        elif "/Query" in args:
            out = "".join(f'"\\{n}","N/A","Ready"\n' for n in ("Fieldkit thermal keeper", "Fieldkit keeper", "OneOther"))
        else:
            calls.append(args)
        return types.SimpleNamespace(stdout=out, returncode=0)
    assert schedule.move_timers(old, new, "win32", run, scratch=tmp_path) == ["Fieldkit thermal keeper"]
    assert [c[4] for c in calls] == ["Fieldkit thermal keeper"]
    assert (tmp_path / "moved-Fieldkit-thermal-keeper.xml").read_text(encoding="utf-16") == xml.format(new)
    assert schedule.move_timers(old, None, "win32", run, scratch=tmp_path) == [], "one plain copy: nothing to move"


def test_a_timer_text_whose_small_letters_are_longer_is_moved_whole(tmp_path):
    """G17.77: the place was counted in the lowered text. A capital I with a dot becomes two characters when lowered, so
    every place after it was one too far and the task file was written broken."""
    old, new = "C:\\Work\\Fieldkit", "C:\\Work\\Fieldkit-installed"
    xml = ("<Task><Author>\u0130rem \u0130</Author><Actions><Exec><WorkingDirectory>{0}</WorkingDirectory></Exec>"
           "<Exec><WorkingDirectory>{1}</WorkingDirectory></Exec></Actions></Task>")
    calls = []

    def run(args, **kw):
        out = ""
        if "/XML" in args and "/Query" in args:
            out = xml.format(old.upper(), old)
        elif "/Query" in args:
            out = '"\\Fieldkit keeper","N/A","Ready"\n'
        else:
            calls.append(args)
        return types.SimpleNamespace(stdout=out, returncode=0)
    assert len("\u0130".lower()) == 2
    assert schedule.move_timers(old, new, "win32", run, scratch=tmp_path) == ["Fieldkit keeper"]
    assert (tmp_path / "moved-Fieldkit-keeper.xml").read_text(encoding="utf-16") == xml.format(new, new), "both folders, nothing else"


def test_linux_and_macos_timers_move_too(tmp_path):
    units, agents = tmp_path / ".config/systemd/user", tmp_path / "Library/LaunchAgents"
    units.mkdir(parents=True)
    agents.mkdir(parents=True)
    (units / "fieldkit-link.service").write_text("WorkingDirectory=/w/Fieldkit\nEnvironment=PYTHONPATH=/w/Fieldkit\nExecStart=/w/Fieldkit/x\n")
    (units / "other.service").write_text("WorkingDirectory=/w/Fieldkit\n")
    (agents / "com.fieldkit.net.plist").write_text("<string>/w/Fieldkit</string>\n")
    new, ran = "/w/Fieldkit-installed", []

    def run(args, **kw):
        ran.append(args)
    assert schedule.move_timers("/w/Fieldkit", new, "linux", run, home=tmp_path) == ["fieldkit-link.service"]
    assert (units / "fieldkit-link.service").read_text() == (
        f"WorkingDirectory={new}\nEnvironment=PYTHONPATH={new}\nExecStart=/w/Fieldkit/x\n")
    assert "installed" not in (units / "other.service").read_text() and ran == [["systemctl", "--user", "daemon-reload"]]
    assert schedule.move_timers("/w/Fieldkit", new, "linux", run, home=tmp_path) == [], "already there"
    assert schedule.move_timers("/w/Fieldkit", new, "darwin", run, home=tmp_path) == ["com.fieldkit.net.plist"] and len(ran) == 1


def test_a_start_refused_because_the_round_still_runs_is_busy_not_failed():
    """G18.43: Windows code 0x800710E0 (2147489024, or -2147477280 signed) is no fault of the timer."""
    names = {"Fieldkit keeper": "2147489024", "Fieldkit hog watch": "-2147477280", "Fieldkit net": "1"}
    answers = {n: _row(n, c) for n, c in names.items()}
    answers["all"] = "".join(f'"\\{n}","N/A","Bereit"\n' for n in names)
    assert schedule.failing("win32", _run(answers)) == [("Fieldkit net", "1")]
