import io
import json
import os
import time
from fieldkit.autopilot import repeatrefused as rr
from fieldkit.autopilot import toolrouter as tr


def _call(tmp, cmd="archive x"):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "transcript_path": str(tmp / "t.jsonl"), "cwd": str(tmp)}


def test_repeat_unchanged_is_named(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "r"))
    c = _call(tmp_path)
    assert rr.repeat_reason(c) is None
    rr.remember(c, "first reason")
    rr.remember(c, "second reason")
    assert "nothing has changed" in rr.repeat_reason(c)


def test_an_old_refusal_never_stops_a_call_the_gate_allows_now(tmp_path, monkeypatch, capsys):
    """2026-12-24: the remembered answer was asked only for calls the gate allowed, so all it could do was stop good work."""
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "r"))
    answers = [tr._deny("not yet"), tr._deny("not yet"), None]
    monkeypatch.setattr(tr, "verdict", lambda call: answers.pop(0))
    said = []
    for _ in range(3):
        tr.hook(io.StringIO(json.dumps(_call(tmp_path))))
        said.append(capsys.readouterr().out)
    assert "deny" in said[0] and "REPEAT" not in said[0]
    assert "deny" in said[1] and "REPEAT" in said[1] and "not yet" in said[1]
    assert "deny" not in said[2]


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
