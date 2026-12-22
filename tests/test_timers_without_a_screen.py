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
