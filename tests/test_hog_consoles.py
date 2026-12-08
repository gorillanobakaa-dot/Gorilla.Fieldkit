import argparse
import json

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
