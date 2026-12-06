import json
import time

from fieldkit.lifecycle import roundup


def _transcript(tmp_path, report="x" * 50 + " LEFT: the finisher does this"):
    p = tmp_path / "t.jsonl"
    rows = [
        {"type": "user", "message": {"content": "please fix the thing"}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"},
                                                      {"type": "text", "text": report}]}},
    ]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return p


def test_read_transcript_takes_last_report_and_counts_calls(tmp_path):
    f = roundup.read_transcript(_transcript(tmp_path))
    assert f["calls"] == 1 and "LEFT" in f["last_report"] and f["last_user"] == "please fix the thing"


def test_read_transcript_missing_file_is_empty(tmp_path):
    assert roundup.read_transcript(tmp_path / "nope.jsonl")["last_report"] == ""


def _row(i="local_abcdef12-0000", last=0):
    return {"id": i, "title": "T", "archived": False, "cwd": "C:/x", "last": last, "parent": "", "prs": [],
            "calls": 2, "last_user": "u", "last_report": "r" * 50, "transcript": ""}


def test_handover_writes_one_brief_each_and_finisher(tmp_path):
    out = roundup.handover(tmp_path / "o", rows=[_row(), _row("local_99999999-1")])
    names = sorted(p.name for p in out.glob("*.md"))
    assert "FINISHER.md" in names and "ROUNDUP.md" in names and len(names) == 4
    assert "Do only the LEFT items" in (out / "01-abcdef12.md").read_text(encoding="utf-8")


def test_retire_lists_only_briefed_quiet_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_out_dir", lambda: tmp_path)
    out = roundup.handover(tmp_path / "20261206-000000", rows=[_row(last=1)])
    quiet = _row(last=1)
    busy = _row("local_99999999-1", last=time.time())
    ready, why = roundup.retire(out, rows=[quiet, busy])
    assert [r["id"] for r in ready] == [quiet["id"]] and not why


def _call(target):
    return {"tool_name": "mcp__ccd_session_mgmt__send_message", "tool_input": {"session_id": target}}


def test_fanout_refuses_third_target_and_override(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    assert roundup.fanout_refusal(_call("a")) is None and roundup.fanout_refusal(_call("b")) is None
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_call("c"))
    assert roundup.fanout_refusal(_call("a")) is None
    monkeypatch.setenv("FIELDKIT_FANOUT_OK", "1")
    assert roundup.fanout_refusal(_call("c")) is None


def test_fanout_ignores_other_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    assert roundup.fanout_refusal({"tool_name": "Bash", "tool_input": {}}) is None
