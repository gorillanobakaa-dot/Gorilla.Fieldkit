"""fk harvest, stage B: store files become events; a bad line is skipped; an unknown format is refused."""
import json

import pytest
import zstandard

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

def test_codex_zst(tmp_path):
    rows = [{"type": "session_meta", "payload": {"id": "C1"}},
            {"timestamp": "2026-12-01T00:00:00Z", "type": "response_item",
             "payload": {"type": "function_call", "name": "shell", "arguments": json.dumps({"command": ["git", "status"]})}},
            {"type": "response_item", "payload": {"type": "function_call_output", "output": "clean"}}]
    p = tmp_path / "rollout-a.jsonl.zst"
    p.write_bytes(zstandard.ZstdCompressor().compress("\n".join(map(json.dumps, rows)).encode()))
    ev = list(read.read(p, "codex-rollout"))
    assert ev[0]["kind"] == "command" and ev[0]["text"] == "git status" and ev[0]["session"] == "C1"
    assert ev[1]["result"] == "clean"

def test_unknown_format(tmp_path):
    with pytest.raises(ValueError):
        list(read.read(tmp_path / "x", "nope"))
