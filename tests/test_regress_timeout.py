import subprocess

from fieldkit.method import regress


def test_timeout_keeps_partial_output(tmp_path, monkeypatch):
    monkeypatch.setattr(regress, "STORE", tmp_path)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired("x", 1, output=b"PASS: a\nFAIL: b\n", stderr=None)

    monkeypatch.setattr(regress.fkproc, "run_idle", boom)
    rec = regress.record("t", ["x"])
    assert rec["tests"] == {"a": "pass", "b": "fail"} and rec["exit"] is None
    assert rec["tail"][-1].startswith("(stopped: no progress")


def test_a_slow_run_is_not_cut_by_a_clock(tmp_path, monkeypatch):
    monkeypatch.setattr(regress, "STORE", tmp_path)
    seen = {}

    def run_idle(cmd, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(cmd, 0, "PASS: a\n", "")
    monkeypatch.setattr(regress.fkproc, "run_idle", run_idle)
    assert regress.record("t", ["x"])["tests"] == {"a": "pass"} and "timeout" not in seen
