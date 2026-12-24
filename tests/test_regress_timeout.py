import subprocess

from fieldkit.method import regress


def test_timeout_keeps_partial_output(tmp_path, monkeypatch):
    monkeypatch.setattr(regress, "STORE", tmp_path)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired("x", 1, output=b"PASS: a\nFAIL: b\n", stderr=None)

    monkeypatch.setattr(regress.fkproc, "run", boom)
    rec = regress.record("t", ["x"])
    assert rec["tests"] == {"a": "pass", "b": "fail"} and rec["exit"] is None
    assert rec["tail"][-1].startswith("(stopped at")
