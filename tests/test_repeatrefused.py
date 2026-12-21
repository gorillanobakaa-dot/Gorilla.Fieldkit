import os
import time
from fieldkit.autopilot import repeatrefused as rr


def _call(tmp, cmd="archive x"):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "transcript_path": str(tmp / "t.jsonl"), "cwd": str(tmp)}


def test_repeat_unchanged_is_refused_with_first_reason(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "r"))
    c = _call(tmp_path)
    assert rr.repeat_reason(c) is None
    rr.remember(c, "first reason")
    rr.remember(c, "second reason")
    assert "first reason" in rr.repeat_reason(c)
    assert "second reason" not in rr.repeat_reason(c)


def test_change_in_between_allows_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "r"))
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("a")
    c = _call(tmp_path)
    rr.remember(c, "why")
    assert rr.repeat_reason(c)
    time.sleep(0.05)
    (tmp_path / ".git" / "HEAD").write_text("b")
    os.utime(tmp_path / ".git" / "HEAD", None)
    assert rr.repeat_reason(c) is None


def test_window_expires_and_other_call_unaffected(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "r"))
    c = _call(tmp_path)
    rr.remember(c, "why", now=1000)
    assert rr.repeat_reason(c, now=1000 + rr.WINDOW + 1) is None
    assert rr.repeat_reason(_call(tmp_path, "other"), now=1001) is None
