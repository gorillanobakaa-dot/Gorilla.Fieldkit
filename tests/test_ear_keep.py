"""The always-on ear (owner order 2026-12-10): a dead ear is a finding (exit 3), every round takes notes in and
escalates without stopping on a failure, and both service managers get a recipe with no administrator."""
import json
import time
from types import SimpleNamespace

import pytest

from fieldkit.peers import ear_keep as ek


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    return tmp_path


def fake_run(ok=True):
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        return SimpleNamespace(returncode=0 if ok else 1, stdout="enabled" if ok else "", stderr="" if ok else "no")
    run.calls = calls
    return run


def test_no_heartbeat_is_down():
    assert ek.state()["up"] is False


def test_fresh_heartbeat_with_live_pid_is_up():
    ek.beat(1000.0)
    assert ek.state(1010.0, alive=lambda p: True)["up"] is True


def test_stale_heartbeat_or_dead_pid_is_down():
    ek.beat(1000.0)
    assert ek.state(1000.0 + ek.STALE_S + 1, alive=lambda p: True)["up"] is False
    assert ek.state(1001.0, alive=lambda p: False)["up"] is False


def test_status_exit_3_when_down_or_not_kept(monkeypatch):
    code, lines = ek.status_report(platform="linux", run=fake_run(True), alive=lambda p: True)
    assert code == 3 and any("EAR DOWN" in x for x in lines)
    ek.beat()
    assert ek.status_report(platform="linux", run=fake_run(True), alive=lambda p: True)[0] == 0
    assert ek.status_report(platform="linux", run=fake_run(False), alive=lambda p: True)[0] == 3


def test_round_survives_a_broken_step_and_beats():
    res = ek.one_round(now=time.time(), ingest=lambda: 1 / 0, sync=lambda: 2, escalate=lambda: {"zero": 0})
    assert res["ingest"].startswith("error ZeroDivisionError") and res["sync"] == 2
    assert json.loads(ek.beat_path().read_text())["pid"]


def test_linux_install_writes_a_restarting_user_unit(home):
    run = fake_run(True)
    code, lines = ek.install(platform="linux", run=run, home=home)
    unit = (home / ".config" / "systemd" / "user" / ek.SERVICE).read_text()
    assert code == 0 and "Restart=always" in unit and "peers ear run" in unit
    assert ["systemctl", "--user", "enable", "--now", ek.SERVICE] in run.calls
    assert any(c[:2] == ["loginctl", "enable-linger"] for c in run.calls)


def test_windows_install_is_a_user_task_every_5_minutes_without_a_window(tmp_path):
    exe = tmp_path / "python.exe"
    exe.write_text("")
    (tmp_path / "pythonw.exe").write_text("")
    assert ek.python_for_service("win32", exe).endswith("pythonw.exe")
    run = fake_run(True)
    code, _ = ek.install(platform="win32", run=run)
    create = run.calls[0]
    assert code == 0 and create[:2] == ["schtasks", "/Create"] and "/RU" not in create
    assert create[create.index("/MO") + 1] == "5" and "peers ear run" in create[-1]


def test_failed_install_is_exit_3():
    assert ek.install(platform="win32", run=fake_run(False))[0] == 3
    assert ek.install(platform="sunos")[0] == 3


def test_uninstall_is_the_way_back_from_install_on_both_systems(home):
    run = fake_run(True)
    ek.install(platform="linux", run=run, home=home)
    unit = home / ".config" / "systemd" / "user" / ek.SERVICE
    assert unit.is_file()
    code, _ = ek.uninstall(platform="linux", run=run, home=home)
    assert code == 0 and not unit.exists()
    assert ["systemctl", "--user", "disable", "--now", ek.SERVICE] in run.calls
    run = fake_run(True)
    assert ek.uninstall(platform="win32", run=run)[0] == 0
    assert ["schtasks", "/Delete", "/F", "/TN", ek.TASK] in run.calls


def test_a_good_install_is_journaled_with_uninstall_as_its_inverse(home, monkeypatch):
    from fieldkit.method import undo
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(home / "undo"))
    ek._journal_install(3)                                    # a failed install is not journaled
    assert not list((home / "undo").glob("journal-*.jsonl"))
    ek._journal_install(0)
    line = json.loads(next((home / "undo").glob("journal-*.jsonl")).read_text(encoding="utf-8").splitlines()[0])
    assert line["kind"] == "command" and line["inverse"][-2:] == ["ear", "uninstall"] and undo.cannot_undo("peers-ear") is False
