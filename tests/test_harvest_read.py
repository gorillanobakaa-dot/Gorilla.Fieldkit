"""fk harvest, stage B: store files become events; a bad line is skipped; an unknown format is refused."""
import json

import pytest

from fieldkit.harvest import read

def test_claude_command_and_result(tmp_path):
    p = tmp_path / "s.jsonl"
    rows = [{"sessionId": "S", "timestamp": "2026-12-01T00:00:00Z", "cwd": "/x",
             "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "ls"}},
                                                          {"type": "text", "text": "hi"}]}},
            {"message": {"role": "user", "content": [{"type": "tool_result", "content": "out"}]}}]
    p.write_text("not json\n" + "\n".join(map(json.dumps, rows)), encoding="utf-8")
    ev = list(read.read(p, "claude-jsonl"))
    assert [e["kind"] for e in ev] == ["command", "message", "event"]
    assert ev[0]["text"] == "ls" and ev[0]["session"] == "S" and ev[2]["result"] == "out"

def _codex_rows():
    return [{"type": "session_meta", "payload": {"id": "C1"}},
            {"timestamp": "2026-12-01T00:00:00Z", "type": "response_item",
             "payload": {"type": "function_call", "name": "shell", "arguments": json.dumps({"command": ["git", "status"]})}},
            {"type": "response_item", "payload": {"type": "function_call_output", "output": "clean"}}]

def _check_codex(ev):
    assert ev[0]["kind"] == "command" and ev[0]["text"] == "git status" and ev[0]["session"] == "C1"
    assert ev[1]["result"] == "clean"

def test_codex_plain_jsonl(tmp_path):
    """Runs on every CI machine: no compression package needed."""
    p = tmp_path / "rollout-a.jsonl"
    p.write_text("\n".join(map(json.dumps, _codex_rows())), encoding="utf-8")
    _check_codex(list(read.read(p, "codex-rollout")))

def test_codex_zst(tmp_path):
    zstandard = pytest.importorskip("zstandard")      # only to WRITE the fixture; read.py also takes stdlib zstd
    p = tmp_path / "rollout-a.jsonl.zst"
    p.write_bytes(zstandard.ZstdCompressor().compress("\n".join(map(json.dumps, _codex_rows())).encode()))
    ev = list(read.read(p, "codex-rollout"))
    assert ev[0]["kind"] == "command" and ev[0]["text"] == "git status" and ev[0]["session"] == "C1"
    assert ev[1]["result"] == "clean"

def test_unknown_format(tmp_path):
    with pytest.raises(ValueError):
        list(read.read(tmp_path / "x", "nope"))

def test_copilot_events(tmp_path):
    p = tmp_path / "SID" / "events.jsonl"
    p.parent.mkdir()
    rows = [{"type": "session.start", "data": {"sessionId": "P1", "context": {"cwd": "/w"}}},
            {"type": "user.message", "timestamp": "2026-12-01T00:00:00Z", "data": {"content": "hi"}},
            {"type": "tool.execution_start", "data": {"toolName": "powershell", "arguments": {"command": "dir"}}},
            {"type": "tool.execution_complete", "data": {"result": {"content": "ok"}}},
            {"type": "session.error", "data": {"message": "quota"}}]
    p.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    ev = list(read.read(p, "copilot-events"))
    assert [e["kind"] for e in ev] == ["message", "command", "event", "event"]
    assert ev[1]["text"] == "dir" and ev[1]["session"] == "P1" and ev[2]["result"] == "ok" and ev[3]["result"] == "quota"
