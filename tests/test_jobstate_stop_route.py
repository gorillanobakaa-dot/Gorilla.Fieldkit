"""The tool router's stop_session gate (PR 998, comms and reports): it is wired in, only for stop_session, and a
broken gate refuses (fails closed)."""
from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import sitrepgate

STOP = {"tool_name": "mcp__ccd__stop_session", "tool_input": {}}


def test_stop_session_is_refused_with_the_gates_words(monkeypatch):
    monkeypatch.setattr(sitrepgate, "stop_refusal", lambda call: "STATE FILE IS STALE")
    assert toolrouter._jobstate_stop(STOP) == "STATE FILE IS STALE"
    assert "STATE FILE IS STALE" in str(toolrouter.verdict(dict(STOP)))


def test_another_tool_never_reaches_the_gate(monkeypatch):
    monkeypatch.setattr(sitrepgate, "stop_refusal", lambda call: "STATE FILE IS STALE")
    assert toolrouter._jobstate_stop({"tool_name": "Read"}) is None


def test_a_broken_gate_refuses(monkeypatch):
    def boom(call):
        raise RuntimeError("x")

    monkeypatch.setattr(sitrepgate, "stop_refusal", boom)
    assert "STOP REFUSED (JOB STATE)" in toolrouter._jobstate_stop(STOP)
