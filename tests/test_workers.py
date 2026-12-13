"""Plan G11.18: workers never reach the owner, and every started session knows its chain."""
import io
import json

from fieldkit.autopilot import ownercmd, toolrouter
from fieldkit.lifecycle import workers

RECS = {"local_boss": {"cliSessionId": "aaa"}, "local_w": {"cliSessionId": "bbb", "spawnedFrom": {"sessionId": "local_boss"}}}


def test_who_is_a_worker():
    assert workers.coordinator("bbb", RECS, {}) == "local_boss"
    assert workers.coordinator("aaa", RECS, {}) is None
    assert workers.coordinator("zzz", RECS, {"FIELDKIT_AUTOPILOT": "1"}) == ""


def test_a_question_tool_in_a_worker_is_refused_and_written_down(monkeypatch):
    seen = []
    monkeypatch.setattr(workers, "coordinator", lambda s, *a, **k: "local_boss" if s == "bbb" else None)
    monkeypatch.setattr(workers, "log_defect", lambda s, what, *a, **k: seen.append(what))
    for call in ({"tool_name": "AskUserQuestion", "tool_input": {}},
                 {"tool_name": "mcp__ccd_turn__wrap_up", "tool_input": {"ask": "Ship it?"}}):
        said = toolrouter._worker_ask(dict(call, session_id="bbb"))
        assert "--to local_boss" in said
        assert toolrouter._worker_ask(dict(call, session_id="aaa")) is None
    assert toolrouter._worker_ask({"tool_name": "mcp__ccd_turn__wrap_up", "tool_input": {"recap": "x"},
                                   "session_id": "bbb"}) is None
    assert len(seen) == 2


def test_a_closing_question_from_a_worker_is_sent_back(monkeypatch, tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"type": "assistant", "message": {"content": "Done. Shall I push it?"}}) + "\n", "utf-8")
    monkeypatch.setattr(workers, "coordinator", lambda s, *a, **k: "local_boss")
    monkeypatch.setattr(workers, "log_defect", lambda *a, **k: None)
    out = io.StringIO()
    ownercmd.stop_hook(io.StringIO(json.dumps({"transcript_path": str(t), "session_id": "bbb"})), out)
    assert "WORKER SESSION" in json.loads(out.getvalue())["reason"]


def test_a_started_session_is_told_its_chain_once():
    call = {"tool_name": "mcp__ccd_session__start_session", "session_id": "aaa", "tool_input": {"prompt": "Do X."}}
    new = workers.with_chain(call, RECS, "claude:12345678@L15")
    assert "Your coordinator: local_boss. Zero: claude:12345678@L15" in new["prompt"]
    assert workers.with_chain(dict(call, tool_input=new), RECS, "z") is None
    assert workers.with_chain({"tool_name": "Bash", "tool_input": {"prompt": "x"}}, RECS, "z") is None


def test_an_owner_interruption_is_logged_with_its_cause(tmp_path):
    import json
    from fieldkit.lifecycle import workers
    p = tmp_path / "log.jsonl"
    workers.log_defect("s1", "AskUserQuestion", path=p, cause="asked the owner")
    assert json.loads(p.read_text(encoding="utf-8"))["cause"] == "asked the owner"
