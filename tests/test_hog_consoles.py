import argparse
import json

import pytest

from fieldkit.hog import consoles


def _r(pid, name, ppid, created=0, cmd="", session_id=1):
    return {"pid": pid, "name": name, "ppid": ppid, "created": created, "cmd": cmd, "session_id": session_id}


def test_only_hosts_with_no_child_and_no_live_creator_are_empty():
    rows = [_r(1, "explorer.exe", 0), _r(2, "conhost.exe", 1), _r(3, "bash.exe", 2),      # 2 has a child: a live shell
            _r(4, "conhost.exe", 999), _r(5, "conhost.exe", 1),                          # 4: creator gone; 5: creator alive
            _r(6, "OpenConsole.exe", 999), _r(7, "OpenConsole.exe", 1), _r(8, "pythonw.exe", 999)]
    assert consoles.empty_hosts(rows, now=10_000) == [4, 6]


def _handed_over(conhost_parent=50):
    """What Windows 11 makes for a console program that opens in Windows Terminal (measured 2026-12-08)."""
    return [_r(1600, "svchost.exe", 900), _r(900, "services.exe", 0), _r(50, "powershell.exe", 900, created=1000),
            _r(51, "conhost.exe", conhost_parent, created=1000.03), _r(52, "OpenConsole.exe", 1600, created=1000.05),
            _r(53, "WindowsTerminal.exe", 1600, created=1000.12)]


def test_a_terminal_in_use_is_never_closed():
    assert consoles.empty_hosts(_handed_over(), now=10_000, min_age_s=60) == []
    tab = [_r(60, "WindowsTerminal.exe", 0), _r(61, "OpenConsole.exe", 60), _r(62, "pwsh.exe", 60)]
    assert consoles.empty_hosts(tab, now=10_000, min_age_s=60) == []


def test_a_handed_over_console_is_empty_when_its_program_is_gone():
    rows = [r for r in _handed_over() if r["pid"] not in (50, 51)]
    assert consoles.empty_hosts(rows, now=10_000, min_age_s=60) == [52]
    other = _r(70, "conhost.exe", 900, created=5000)                          # somebody else's console, made much later
    assert consoles.empty_hosts([*rows, other], now=10_000, min_age_s=60) == [52]


def test_a_console_whose_starter_ended_is_kept_while_a_program_reports_it():
    rows = _handed_over(conhost_parent=999)                                   # the starter is gone
    assert consoles.empty_hosts(rows, now=10_000, min_age_s=60) == [51, 52]
    consoles.mark_hosts(rows, read=lambda pids: {50: 51})                     # powershell still uses conhost 51
    assert consoles.empty_hosts(rows, now=10_000, min_age_s=60) == []


@pytest.mark.parametrize("name", ["agy.exe", "codex.exe", "kiro-cli.exe", "opencode.exe", "claude.exe", "some-new-agent.exe"])
def test_every_program_in_a_terminal_is_safe_whatever_its_name(name):
    rows = [*_handed_over(), _r(54, name, 50, created=1001)]
    assert consoles.empty_hosts(rows, now=10_000, min_age_s=60) == []
    assert consoles.floods(rows, {53: 25}, now=10_000) == []                  # 25 windows, one of them in use


def test_a_flood_of_handed_over_windows_without_a_program_is_still_stopped():
    rows = [r for r in _handed_over() if r["pid"] not in (50, 51)]
    assert consoles.floods(rows, {53: 25}, now=10_000) == [53]


def _storm(n=1000, t0=5000.0):
    """The storm of 2026-12-07: n windows in a minute in one terminal, every program in them already ended."""
    return [_r(10_000 + i, "OpenConsole.exe", 1600, created=t0 + i * 60 / n) for i in range(n)]


def test_a_storm_is_still_cleaned_while_an_agent_works():
    rows = [*_handed_over(), _r(54, "agy.exe", 50, created=1001), *_storm()]
    gone = consoles.empty_hosts(rows, now=5200, min_age_s=60)
    assert len(gone) == 1000 and 52 not in gone


def test_one_living_program_inside_the_storm_shields_three_consoles_not_hundreds():
    rows = [*_storm(), _r(1600, "svchost.exe", 0), _r(80, "agy.exe", 0, created=5030), _r(81, "conhost.exe", 80, created=5030.01)]
    assert len(consoles.empty_hosts(rows, now=5200, min_age_s=60)) == 997


def test_a_storm_in_progress_or_a_huge_flood_is_stopped_even_with_a_program_in_it():
    rows = _handed_over()
    assert consoles.floods(rows, {53: consoles.FLOOD_HARD}, now=10_000) == [53]
    short = [dict(r, created=9_995 + r["created"] % 1) if r["pid"] in (50, 51, 52) else r for r in rows]
    assert consoles.floods(short, {53: 25}, now=10_000) == [53]               # only a program 5 s old


class _P:
    pid = 2_000_000_005

    def __init__(self, name, cmd=(), tty="/dev/pts/1"):
        self._n, self._c, self._t = name, list(cmd), tty

    def name(self):
        return self._n

    def cmdline(self):
        return self._c

    def terminal(self):
        return self._t


def test_coding_agents_in_a_terminal_are_recognized(monkeypatch):
    monkeypatch.setattr(consoles.sys, "platform", "linux")
    for p in (_P("agy"), _P("codex"), _P("kiro-cli"), _P("opencode"), _P("node", ["node", "/usr/lib/gemini.js"])):
        assert consoles.terminal_agent(p), p.name()
    assert not consoles.terminal_agent(_P("telegram"))
    assert not consoles.terminal_agent(_P("codex", tty=None))                 # the desktop app has no terminal


def test_an_agent_whose_console_is_unknown_counts_as_in_a_terminal(monkeypatch):
    monkeypatch.setattr(consoles.sys, "platform", "win32")
    monkeypatch.setattr(consoles, "reported_hosts", lambda pids: None)
    assert consoles.terminal_agent(_P("agy.exe")) and not consoles.terminal_agent(_P("telegram.exe"))


def test_no_answer_from_windows_stops_nothing():
    rows = consoles.mark_hosts([_r(4, "conhost.exe", 999), _r(6, "OpenConsole.exe", 999)], read=lambda pids: None)
    assert consoles.empty_hosts(rows, now=10_000) == []


def test_a_new_host_is_never_taken():
    assert consoles.empty_hosts([_r(4, "conhost.exe", 999, created=9_900)], now=10_000) == []


def test_floods_use_60s_min_age():
    rows = [_r(10, "WindowsTerminal.exe", 1, created=900),   # 100s old >= 60s -> reaped
            _r(11, "WindowsTerminal.exe", 1, created=970)]   # 30s old < 60s -> kept
    wins = {10: 25, 11: 25}
    assert consoles.floods(rows, wins, now=1000) == [10]


def test_orphan_shells_detection_and_safety():
    rows = [
        _r(1, "explorer.exe", 0, created=10),
        _r(2, "pwsh.exe", 1, created=20, cmd="pwsh -NoExit"),                            # ancestor of self (pid 3)
        _r(3, "python.exe", 2, created=30),
        # Safe to reap: dead parent, no children, non-interactive, >= 60s old
        _r(10, "powershell.exe", 999, created=100, cmd="powershell.exe -NoProfile -NonInteractive -Command x"),
        _r(11, "pwsh.exe", 998, created=100, cmd="pwsh -Command y"),
        _r(12, "cmd.exe", 997, created=100, cmd="cmd.exe /c dir"),
        _r(13, "pwsh.exe", 1, created=100, cmd="pwsh -File z.ps1", session_id=0),        # live parent=1? wait: live parent skipped
        # Unsafe to reap -> must be skipped
        _r(20, "powershell.exe", 1, created=100, cmd="powershell -NonInteractive -Command x"),  # live parent 1
        _r(21, "cmd.exe", 996, created=100, cmd="cmd /c wait"),                                # has live child 22
        _r(22, "python.exe", 21, created=105),
        _r(23, "pwsh.exe", 995, created=100, cmd="pwsh -NoExit"),                              # interactive -NoExit
        _r(24, "cmd.exe", 994, created=100, cmd="cmd.exe /k echo hi"),                         # interactive /k
        _r(25, "pwsh.exe", 993, created=100, cmd="pwsh -Command z"),                           # visible window
        _r(26, "powershell.exe", 992, created=980, cmd="powershell -NonInteractive -Command x"),  # too young (20s)
        _r(27, "pwsh.exe", 991, created=100, cmd="pwsh"),                                      # bare interactive session
        # Parent PID reused (newer than child created=100) -> creator gone!
        _r(30, "svchost.exe", 1, created=500),
        _r(31, "cmd.exe", 30, created=100, cmd="cmd.exe /c echo reused"),
    ]
    wins = {25: 1}
    exclude = consoles.ancestors(rows, 3)
    assert exclude == {3, 2, 1}
    got = consoles.orphan_shells(rows, now=1000, wins=wins, exclude_pids=exclude)
    assert [x["pid"] for x in got] == [10, 11, 12, 31]


def test_consoles_main_reports_orphan_shells_json_and_human(monkeypatch, capsys):
    sample = {
        "hosts": 1,
        "groups": {"conhost": [5]},
        "fieldkit_owned": [],
        "empty": 0,
        "stopped": 0,
        "terminal_windows": 1,
        "floods": [],
        "floods_stopped": 0,
        "orphan_shells": [42],
        "orphan_shells_detail": [{"pid": 42, "name": "pwsh.exe", "ppid": 999, "age_s": 120, "cmd": "pwsh -Command x"}],
        "orphan_shells_stopped": 0,
    }
    monkeypatch.setattr(consoles, "audit", lambda reap=False: dict(sample))
    rc = consoles.main(argparse.Namespace(reap=False, json=True, scan_repo=None))
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["orphan_shells"] == [42]
    assert data["orphan_shells_detail"][0]["name"] == "pwsh.exe"

    rc2 = consoles.main(argparse.Namespace(reap=False, json=False, scan_repo=None))
    out = capsys.readouterr().out
    assert rc2 == 0
    assert "orphan shells: 1  stopped: 0" in out
    assert "pid=42  pwsh.exe" in out


def test_g19_38_audit_reads_the_table_and_the_windows_once(monkeypatch):
    """One audit pass: one process-table walk and one window count, not four and two."""
    import sys
    import types
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "psutil", types.SimpleNamespace(Process=lambda pid: None))
    calls = {"table": 0, "wins": 0}

    def fake_table(fields):
        calls["table"] += 1
        return [types.SimpleNamespace(info={"pid": 1, "name": "explorer.exe", "ppid": 0, "cmdline": [],
                                            "create_time": 1.0})]

    def fake_wins():
        calls["wins"] += 1
        return {}

    monkeypatch.setattr(consoles, "table_iter", fake_table)
    monkeypatch.setattr(consoles, "window_counts", fake_wins)
    monkeypatch.setattr(consoles, "reported_hosts", lambda pids: {})
    monkeypatch.setattr(consoles, "_win_session_id", lambda pid: 1)
    consoles.audit(reap=False)
    assert calls == {"table": 1, "wins": 1}
