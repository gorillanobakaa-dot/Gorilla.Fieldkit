"""2026-12-11: a reused parent PID made the container walk adopt system trees (services, svchost, the fan control) and
liveness killed what it could every minute; Explorer crashed 13 times. The walk must refuse a "child" older than its
parent, protected processes are never stopped, and a record that lists one is set aside, not acted on."""
import getpass
import json
import threading

from fieldkit.core import contain, liveness


class _P:
    def __init__(self, pid, ppid, ct):
        self.info = {"pid": pid, "ppid": ppid, "create_time": ct, "status": "running"}


def test_walk_ignores_tree_under_a_reused_parent_pid(monkeypatch):
    # root 10 (ct 200) has a real child 11; "services.exe" 12 (ct 50) and its child 13 name 10 as their parent only
    # because PID 10 was reused after their real parent exited.
    table = [_P(10, 1, 200.0), _P(11, 10, 201.0), _P(12, 10, 50.0), _P(13, 12, 60.0)]
    monkeypatch.setattr(contain, "IS_WIN", True)
    monkeypatch.setattr(contain.sys, "platform", "win32")
    monkeypatch.setattr(contain.psutil, "process_iter", lambda attrs: table)
    c = contain.Container.__new__(contain.Container)
    c.job, c.root, c.root_ct, c.tracked, c._lock = None, 10, 200.0, {10: 200.0}, threading.Lock()
    assert set(c._walk()) == {11}


class _Fake:
    killed = []

    def __init__(self, pid, name, user=None):
        self.pid, self._name, self._user = pid, name, user or getpass.getuser()

    def name(self):
        return self._name

    def username(self):
        return self._user

    def children(self, recursive=False):
        return []

    def kill(self):
        _Fake.killed.append(self.pid)


def _procs(monkeypatch, table):
    _Fake.killed = []
    monkeypatch.setattr(contain.psutil, "Process", lambda pid: table[int(pid)])


def test_stop_pid_never_kills_protected_or_foreign(monkeypatch):
    _procs(monkeypatch, {1: _Fake(1, "TPFanControl.exe"), 2: _Fake(2, "explorer.exe"),
                         3: _Fake(3, "helper.exe", user="NT AUTHORITY\\SYSTEM"), 4: _Fake(4, "cc.exe")})
    for pid in (1, 2, 3, 4):
        liveness.stop_pid(pid, 1.0, same=lambda p, c: True)
    assert _Fake.killed == [4]


def test_record_with_protected_member_is_quarantined_not_killed(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    path = runs / "runbook-x.json"
    path.write_text("{}", encoding="utf-8")
    rec = {"kind": "runbook", "id": "x", "pid": 9, "ctime": 1.0, "_path": str(path),
           "members": {"500": {"ctime": 1.0, "name": "svchost.exe"}, "501": {"ctime": 1.0, "name": "TPFanControl.exe"}}}
    stopped = []
    res = liveness.check(act=True, same=lambda p, c: False, records=[rec], inbox_add=False,
                         stopper=lambda p, c: stopped.append(p) or (True, ""))
    assert stopped == []
    assert [f["state"] for f in res["findings"]] == ["INVALID"]
    assert not path.exists() and (tmp_path / "quarantine" / "runbook-x.json").exists()
    assert json.loads((tmp_path / "quarantine" / "runbook-x.json").read_text()) == {}


def test_protected_list_is_data_and_case_free():
    assert contain.is_protected("TPFANCONTROL.EXE") and contain.is_protected("svchost")
    assert not contain.is_protected("python.exe")
