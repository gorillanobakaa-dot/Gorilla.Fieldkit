"""Sub-agents running at once and the Economy search budget (owner, 2026-12-03 and 2026-12-06): fieldkit/lifecycle/subslots.py.
The child files have the shape a live Explore on Haiku left on 2026-12-06 (Claude Code: toolUseId, then finished)."""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from fieldkit.lifecycle import sessionmode as sm, subslots


@pytest.fixture
def ses(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MODE_DIR", str(tmp_path / "mode"))
    tp = tmp_path / "proj" / "s1.jsonl"
    tp.parent.mkdir()
    tp.write_text("{}\n", encoding="utf-8")
    return tp


def start(tp, use, kind="Explore", model="haiku"):
    return sm.spawn_refusal({"session_id": "s1", "transcript_path": str(tp), "tool_use_id": use, "tool_name": "Agent",
                             "tool_input": {"subagent_type": kind, "model": model, "prompt": "x"}})


def child(tp, use, finished=False, out=50, stop="tool_use", age=0, model="claude-haiku-5-5"):
    d = tp.with_suffix("") / "subagents"
    d.mkdir(parents=True, exist_ok=True)
    meta = {"agentType": "Explore", "toolUseId": use, **({"finished": True} if finished else {})}
    (d / f"agent-{use}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (d / f"agent-{use}.jsonl").write_text(json.dumps(
        {"type": "assistant", "timestamp": "2026-12-06T20:22:17Z", "message": {
            "id": "m-" + use, "model": model, "stop_reason": stop, "content": [],
            "usage": {"input_tokens": 10, "output_tokens": out}}}) + "\n", encoding="utf-8")
    for f in d.glob(f"agent-{use}.*"):
        os.utime(f, (time.time() - age,) * 2)


def test_economy_runs_one_search_at_a_time_and_a_finished_one_frees_the_place(ses):
    for i in range(5):                                   # more than the old three starts
        assert start(ses, f"a{i}") is None
        assert "at most 1 at once" in start(ses, f"b{i}")     # reserved: the child has no files yet
        child(ses, f"a{i}")
        assert "at most 1 at once" in start(ses, f"b{i}")     # running
        child(ses, f"a{i}", finished=True)


def test_a_child_without_the_mark_is_over_when_its_answer_ended_or_it_went_silent(ses):
    child(ses, "a", stop="end_turn")
    assert start(ses, "b") is None
    child(ses, "b", age=subslots.DEAD_S + 60)
    # G14.47: silence alone no longer ends a child (this asserted the 30 minute clock); its parent's answer does
    assert "at most 1 at once" in start(ses, "c")
    with open(ses, "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "b"}]}}) + "\n")
    assert start(ses, "c") is None


def test_two_starts_at_the_same_moment_take_one_place(ses):
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda i: start(ses, f"p{i}"), range(4)))
    assert got.count(None) == 1


@pytest.mark.parametrize("code,cap", [("2", 2), ("3", 4), ("4b", 2), ("5c", 4)])
def test_the_other_modes_run_two_and_four(ses, code, cap):
    sm.write("s1", code)
    for i in range(cap):
        assert start(ses, f"g{i}", "general-purpose", "sonnet") is None
    assert f"at most {cap} at once" in start(ses, "more", "general-purpose", "sonnet")


def test_the_second_economy_slot_is_only_there_when_opened(ses):
    sm.write("s1", "1", second_search=True)
    assert start(ses, "a") is None and start(ses, "b") is None and "at most 2 at once" in start(ses, "c")


def test_economy_still_refuses_every_other_sub_agent(ses):
    assert "SESSION MODE" in start(ses, "a", "general-purpose", "haiku")


def test_the_job_limit_stops_the_next_search_and_is_carried_over_a_rotation(ses):
    child(ses, "a", finished=True, out=10_000_000)       # far over one dollar at any price
    assert "of $1.00" in start(ses, "b")
    for f in (ses.with_suffix("") / "subagents").iterdir():
        f.unlink()
    assert start(ses, "c") is None
    sm.write("s2", "1", search_spent="0.95")
    sm.write("s2", "1")                                  # choosing again does not wipe it
    assert sm.current("s2")["search_spent"] == 0.95
    assert "of $1.00" in subslots.admit({"transcript_path": str(ses.with_name("s2.jsonl")), "tool_use_id": "d"},
                                        sm.current("s2"), ses.with_name("x.json"))


def test_an_unknown_price_refuses(ses):
    child(ses, "a", finished=True, model="nobody-knows-1")
    assert "could not be read" in start(ses, "b")


def test_a_product_whose_children_cannot_be_read_keeps_the_old_count(ses):
    call = {"session_id": "other", "tool_name": "Agent", "tool_input": {"subagent_type": "Explore", "model": "haiku"}}
    assert [sm.spawn_refusal(call) for _ in range(sm.ECONOMY_SEARCHES)] == [None] * sm.ECONOMY_SEARCHES
    assert "are used" in sm.spawn_refusal(call)


def test_a_place_released_after_a_later_gate_refused_the_call_is_free_at_once(ses):
    """L02 / G18.30: a call another gate refused must not keep its reserved place for 120 s."""
    assert start(ses, "u1") is None
    held = sm._path("s1", ".running.json")
    assert "u1" in json.loads(held.read_text(encoding="utf-8"))
    sm.release({"session_id": "s1", "transcript_path": str(ses), "tool_use_id": "u1"})
    assert json.loads(held.read_text(encoding="utf-8")) == {}
    assert start(ses, "u2") is None


def test_a_refusal_from_the_session_mode_is_stale_once_the_mode_is_set(ses, tmp_path, monkeypatch):
    """L03 / G18.30: the repeat guard asks again when the mode file changed since the first refusal."""
    from fieldkit.autopilot import repeatrefused as rr
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    call = {"session_id": "s1", "transcript_path": str(ses), "tool_name": "Agent", "cwd": str(tmp_path),
            "tool_input": {"prompt": "x"}}
    rr.remember(call, "SESSION MODE 1 ...")
    assert rr.repeat_reason(call)
    sm._path("s1").parent.mkdir(parents=True, exist_ok=True)
    sm._path("s1").write_text(json.dumps(sm.record("3")), encoding="utf-8")
    assert rr.repeat_reason(call) is None


def test_route_choose_help_prints_help_and_an_unknown_session_is_refused(capsys, monkeypatch):
    """L05 and L01 / G18.30."""
    from fieldkit.lifecycle import routing
    assert routing.main(["choose", "--help"]) == 0
    assert "--session-mode" in capsys.readouterr().out
    monkeypatch.delenv("CLAUDE_SESSION_ID", raising=False)
    assert routing.main(["choose", "--session-mode", "3"]) == 2
    assert "SESSION_ID" in capsys.readouterr().out
