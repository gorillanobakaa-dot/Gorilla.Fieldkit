"""No archive takes a live side session with it (owner, 2026-10-31: Zero 16's archive_session "self" also archived
Zero 17, the session it had started)."""
import json

from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import nested

CHILD = "local_d1b3d2a2-04c4-4f67-9927-8df8ce250275"
OTHER = "local_aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def transcript(tmp_path, *pairs):
    rows = []
    for k, (name, inp, out) in enumerate(pairs):
        rows.append({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": f"t{k}", "name": name, "input": inp}]}})
        rows.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": f"t{k}", "content": [{"type": "text", "text": out}]}]}})
    p = tmp_path / "s.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return str(p)


START = ("mcp__ccd_session__start_session", {"title": "Zero"}, f"Started session {CHILD} (name zero-17)")
ARCH = {"tool_name": "mcp__ccd_session_mgmt__archive_session", "tool_input": {"session_id": "self"}}


def test_the_incident_archive_self_with_a_nested_child_is_refused(tmp_path):
    t = transcript(tmp_path, START)
    why = nested.pretool({**ARCH, "transcript_path": t}, ok=set(), recs={})
    assert why and CHILD in why and "leave this session idle" in why
    import fieldkit.lifecycle.nested as nm
    nm_load, nm.load_records = nm.load_records, lambda pattern=None: {}
    try:
        v = toolrouter.verdict({**ARCH, "transcript_path": t, "session_id": "x"})
    finally:
        nm.load_records = nm_load
    assert v and v["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_detached_child_still_blocks_and_one_recorded_ok_lets_the_archive_through(tmp_path):
    # 2026-11-01: Zero 21 detached itself, Zero 20 archived itself, and Zero 21 vanished from the sidebar with it
    t = transcript(tmp_path, START, ("mcp__ccd_session_mgmt__detach_session", {"session_id": CHILD},
                                     "This session is now a top-level session."))
    assert nested.pretool({**ARCH, "transcript_path": t}, ok=set(), recs={})
    t2 = transcript(tmp_path, START)
    assert nested.pretool({**ARCH, "transcript_path": t2}, ok={CHILD}, recs={}) is None


def test_a_failed_detach_and_archiving_another_session_are_judged_right(tmp_path):
    t = transcript(tmp_path, START, ("mcp__ccd_session_mgmt__detach_session", {"session_id": CHILD},
                                     "refused: a session the user placed"))
    assert nested.pretool({**ARCH, "transcript_path": t}, ok=set(), recs={})
    other = {"tool_name": "mcp__ccd_session_mgmt__archive_session", "tool_input": {"session_id": OTHER}}
    assert nested.pretool({**other, "transcript_path": t}, ok=set(), recs={}) is None
    assert nested.pretool({"tool_name": "Bash", "tool_input": {}, "transcript_path": t}, ok=set(), recs={}) is None


def test_the_cli_check_exits_3_while_a_child_is_nested(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(nested, "recorded_ok", lambda: set())
    monkeypatch.setattr(nested, "load_records", lambda pattern=None: {})
    assert nested.main(["check", "self", "--transcript", transcript(tmp_path, START)]) == 3
    assert CHILD in capsys.readouterr().out
    assert nested.main(["ok", "not-an-id"]) == 2


NOW = 1793474000.0
PARENT = "local_d7753e49-376d-41b8-8188-143b45ad1d8a"


def rec(sid, cli, parent=None, ago_min=60, detached=False, archived=False, title="t"):
    return {"sessionId": sid, "cliSessionId": cli, "title": title, "lastActivityAt": (NOW - ago_min * 60) * 1000,
            "spawnedFrom": {"sessionId": parent} if parent else None, "lineageDetached": detached,
            "isArchived": archived}


def world(**kw):
    r = {PARENT: rec(PARENT, "02951f75-0000", title="Zero 16"),
         CHILD: rec(CHILD, "a522dfa2-0000", parent=PARENT, ago_min=1, title="Zero 17", **kw)}
    return r


def test_the_real_incident_from_the_app_records_zero16_archiving_itself_is_refused():
    why = nested.verdict("self", "02951f75-0000", world(), zero_cli="a522dfa2", now=NOW)
    assert len(why) == 1 and why[0].startswith("NESTED") and CHILD in why[0]
    why = nested.verdict("self", "02951f75-0000", world(detached=True), "a522dfa2", NOW)  # detached: still listed
    assert len(why) == 1 and why[0].startswith("NESTED") and "leave" in why[0]
    assert nested.verdict("self", "02951f75-0000", world(archived=True), "a522dfa2", NOW) == []


def test_never_archive_the_zero_seat_or_a_running_session_by_id():
    why = nested.verdict(CHILD, "02951f75-0000", world(detached=True), zero_cli="a522dfa2", now=NOW)
    assert [w.split(":")[0] for w in why] == ["ZERO", "RUNNING"]
    r = world(detached=True)
    r[CHILD]["lastActivityAt"] = (NOW - 3600) * 1000
    assert [w.split(":")[0] for w in nested.verdict(CHILD, "x", r, zero_cli="ffffffff", now=NOW)] == []


def test_zero_may_archive_finished_sessions_one_by_one():
    r = world(detached=True)
    assert nested.verdict(PARENT, "a522dfa2-0000", r, zero_cli="a522dfa2", now=NOW)   # its child is still listed
    r = world(archived=True)
    assert nested.verdict(PARENT, "a522dfa2-0000", r, zero_cli="a522dfa2", now=NOW) == []
    assert nested.verdict("local_unknown", "a522dfa2-0000", r, "a522dfa2", NOW) == []


def test_the_hook_uses_the_records_and_says_why():
    call = {"tool_name": "mcp__ccd_session_mgmt__archive_session", "tool_input": {"session_id": "self"},
            "session_id": "02951f75-0000"}
    why = nested.pretool(call, recs=world(), zero_cli="a522dfa2", now=NOW)
    assert why.startswith("ARCHIVE REFUSED") and "NESTED" in why


def test_archive_guard_holds_for_every_agent_not_only_claude():
    """G14.10: Antigravity, Codex and Gemini ids are refused the same way: the Zero seat and a running session."""
    for agent in ("antigravity", "codex", "gemini"):
        zs = f"{agent}:abcd1234@[L15-WIN]"
        why = nested.agent_verdict(agent, "abcd1234-0000", "me", zero_station=zs)
        assert why and why[0].startswith("ZERO")
        assert nested.agent_verdict(agent, "ffff0000", "me", zero_station=zs) == []
        assert nested.agent_verdict(agent, "ffff0000", "me", run_state="RUN_STATE_RUNNING", zero_station="")[0].startswith("RUNNING")
        assert nested.agent_verdict(agent, "abcd1234-0000", "abcd1234-0000", zero_station=zs) == []


def test_antigravity_archive_refuses_a_running_session_and_zero(monkeypatch):
    import pytest
    from fieldkit.lifecycle import antigravity_harness as h
    monkeypatch.setattr(nested, "_zero_station", lambda: "antigravity:zzzz9999@m")
    calls = []

    def post(url, body, csrf, timeout=15.0):
        calls.append(url)
        if url.endswith("/ListConversations"):
            mk = lambda i, rs: {"id": i, "annotations": {"title": i}, "state": {"runState": rs, "updateTime": "2020-01-01T00:00:00Z"}}
            return {"conversations": [mk("busy-1", "RUN_STATE_RUNNING"), mk("zzzz9999-x", "RUN_STATE_IDLE"), mk("done-1", "RUN_STATE_IDLE")]}
        return {}
    env = {"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:1", "ANTIGRAVITY_CSRF_TOKEN": "t", "ANTIGRAVITY_CONVERSATION_ID": "me"}
    for bad in ("busy-1", "zzzz9999-x"):
        with pytest.raises(ValueError, match="ARCHIVE REFUSED"):
            h.archive_conversations([bad], env=env, http_post=post)
    assert not any(u.endswith("/UpdateConversation") for u in calls)
    assert h.archive_conversations(["done-1"], env=env, http_post=post)["ok"]


def test_antigravity_archive_fails_closed_when_the_list_cannot_be_read(monkeypatch):
    """G15.15 (2026-12-14, main red de15879a, Windows only): the guard swallowed a failed list and let the archive
    through. An unreadable list now refuses, and the guard never reads the local rotation records."""
    import pytest
    from fieldkit.antigravity import session_start
    from fieldkit.lifecycle import antigravity_harness as h

    def boom(cid):
        raise OSError("rotation folder busy")
    monkeypatch.setattr(session_start, "is_rotated", boom)
    calls = []

    def post(url, body, csrf, timeout=15.0):
        calls.append(url)
        if url.endswith("/ListConversations"):
            if broken:
                raise OSError("language server gone")
            return {"conversations": [{"id": "done-1", "state": {"runState": "RUN_STATE_IDLE",
                                                                 "updateTime": "2020-01-01T00:00:00Z"}}]}
        return {}
    env = {"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:1", "ANTIGRAVITY_CSRF_TOKEN": "t", "ANTIGRAVITY_CONVERSATION_ID": "me"}
    broken = True
    with pytest.raises(ValueError, match="ARCHIVE REFUSED.*could not be read.*language server gone"):
        h.archive_conversations(["done-1"], env=env, http_post=post)
    assert not any(u.endswith("/UpdateConversation") for u in calls)
    broken = False
    assert h.archive_conversations(["done-1"], env=env, http_post=post)["ok"]     # no rotation read on the way


def test_owner_ordered_archive_with_shown_report_skips_only_running(monkeypatch):
    """G8.7: owner order plus the coordinator's checked report lifts RUNNING; ZERO still refuses."""
    from fieldkit.lifecycle import sitrepgate
    call = {"tool_name": "mcp__ccd_session_mgmt__archive_session", "tool_input": {"session_id": CHILD},
            "session_id": "02951f75-0000", "transcript_path": "t.jsonl"}
    r = world()
    r[CHILD]["lastActivityAt"] = (NOW - 60) * 1000
    assert "RUNNING" in nested.pretool(call, recs=r, zero_cli="ffffffff", now=NOW)
    monkeypatch.setattr(sitrepgate, "owner_order", lambda tp: "arhiveaza")
    monkeypatch.setattr(sitrepgate, "verdict", lambda sid, tp: "no checked sitrep")
    assert "RUNNING" in nested.pretool(call, recs=r, zero_cli="ffffffff", now=NOW)
    monkeypatch.setattr(sitrepgate, "verdict", lambda sid, tp: None)
    assert nested.pretool(call, recs=r, zero_cli="ffffffff", now=NOW) is None
    assert "ZERO" in nested.pretool(call, recs=r, zero_cli="a522dfa2", now=NOW)
    monkeypatch.setattr(sitrepgate, "owner_order", lambda tp: "")
    assert "RUNNING" in nested.pretool(call, recs=r, zero_cli="ffffffff", now=NOW)


def test_g17_24_nested_refusal_is_said_once_then_queued_and_drained(tmp_path, monkeypatch):
    monkeypatch.setattr(nested, "_ok_dir", lambda: tmp_path / "lifecycle" / "detached")
    me = "local_11111111-2222-3333-4444-555555555555"
    recs = {me: {"sessionId": me, "cliSessionId": "abc"},
            CHILD: {"sessionId": CHILD, "spawnedFrom": {"sessionId": me}}}
    call = {**ARCH, "session_id": "abc", "transcript_path": ""}
    first = nested.pretool(call, ok=set(), recs=recs)
    second = nested.pretool(call, ok=set(), recs=recs)
    assert "NESTED" in first and "QUEUED" in first
    assert "NESTED" not in second and "stop retrying" in second
    assert nested.drain(recs) == []
    recs[CHILD]["isArchived"] = True
    assert nested.drain(recs) == [me]
    assert nested.drain(recs) == []
