"""G19.277 (W29): a stopped process tree that survives terminate is reported, never killed on the clock."""
import psutil

import fieldkit.hog as hog
from fieldkit import proc as fkproc
from fieldkit.hog import probe


class _Proc:
    def __init__(self, pid):
        self.pid = pid
        self.killed = False

    def terminate(self):
        pass

    def kill(self):
        self.killed = True

    def create_time(self):
        return 1.0


def test_g19_277_a_survivor_after_terminate_is_left_running(monkeypatch):
    root = _Proc(100)
    child = _Proc(101)
    monkeypatch.setattr(psutil, "Process", lambda pid: root)
    monkeypatch.setattr(probe, "ct", lambda v: v)
    monkeypatch.setattr(fkproc, "tree", lambda pid: [root, child])
    monkeypatch.setattr(psutil, "wait_procs", lambda procs, timeout: ([], list(procs)))
    ok, text = hog.kill({"pid": 100, "ctime": 1.0})
    assert ok is True
    assert "left alone" in text
    assert not root.killed and not child.killed
