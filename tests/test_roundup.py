import json
import time

import pytest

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


def _call(target, sender="s1"):
    return {"tool_name": "mcp__ccd_session_mgmt__send_message", "tool_input": {"session_id": target},
            "session_id": sender}


def _send(target, sender="s1"):
    return {"tool_name": "SendMessage", "tool_input": {"to": target, "message": "x"}, "session_id": sender}


NO_UP = {"recs": {}, "zero_session": ""}


@pytest.fixture(autouse=True)
def _two_slot_window(monkeypatch):
    monkeypatch.setattr(roundup, "FANOUT_MAX", 2)        # the window logic is tested with 2; the real number below


def test_fanout_reaches_five_sessions_and_refuses_the_sixth(tmp_path, monkeypatch):
    monkeypatch.undo()
    assert roundup.FANOUT_MAX == 5                      # owner 2026-12-13: at most 5 open sessions, all reachable
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    monkeypatch.setattr(roundup, "allow_state", lambda now=None: None)
    assert all(roundup.fanout_refusal(_call(t)) is None for t in "abcde")
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_call("f"))


def test_fanout_refuses_third_target_and_no_hidden_override(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    assert roundup.fanout_refusal(_call("a")) is None and roundup.fanout_refusal(_call("b")) is None
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_call("c"))
    assert roundup.fanout_refusal(_call("a")) is None
    monkeypatch.setenv("FIELDKIT_FANOUT_OK", "1")                   # 2026-12-10: no invisible override any more
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_call("c"))


def test_fanout_counts_sendmessage_the_same(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    assert roundup.fanout_refusal(_send("a")) is None and roundup.fanout_refusal(_call("b")) is None
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_send("c"))


def test_fanout_window_is_per_sender(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    assert roundup.fanout_refusal(_call("a", "s1")) is None and roundup.fanout_refusal(_call("b", "s1")) is None
    assert roundup.fanout_refusal(_call("c", "s2")) is None                    # another sender has its own window
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_call("c", "s1"))


def _owner():
    return ""


def _agent():
    return "an AI agent runs this process"


def test_allow_is_owner_only_logged_and_expires(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    with pytest.raises(roundup.Refused):
        roundup.allow("today", owner_check=_agent)
    assert roundup.allow_state() is None and roundup.allow_line() == ""
    now = time.time()
    a = roundup.allow("today", now=now, owner_check=_owner)
    assert roundup.allow_state(now) and "FAN-OUT EXCEPTION ACTIVE" in roundup.allow_line(now)
    assert roundup.allow_state(a["until"] + 1) is None                     # midnight ends it by itself
    roundup.allow_off(now)
    assert roundup.allow_state(now) is None
    log = (tmp_path / "allow.jsonl").read_text().splitlines()
    assert [json.loads(x)["event"] for x in log] == ["allow", "off"]
    with pytest.raises(roundup.Refused):
        roundup.allow("session", owner_check=_owner)                       # a session scope names its session


def test_up_chain_passes_only_with_the_owners_exception(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    up = {"recs": {"local_me": {"cliSessionId": "s1", "spawnedFrom": {"sessionId": "local_boss"}}},
          "zero_session": "local_zero"}
    for t in ("a", "b"):
        assert roundup.fanout_refusal(_call(t), **up) is None
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_send("local_zero"), **up)     # no exception: counted
    roundup.allow("today", owner_check=_owner)
    assert roundup.fanout_refusal(_send("local_zero"), **up) is None                   # up to Zero
    assert roundup.fanout_refusal(_call("local_boss"), **up) is None                   # up to the parent
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_call("sideways"), **up)        # sideways still counts


def test_session_scoped_exception_covers_only_that_session(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    roundup.allow("session", session="s1", owner_check=_owner)
    for s in ("s1", "s2"):
        for t in ("a", "b"):
            roundup.fanout_refusal(_call(t, s), recs={}, zero_session="local_zero")
    assert roundup.fanout_refusal(_call("local_zero", "s1"), recs={}, zero_session="local_zero") is None
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(_call("local_zero", "s2"), recs={}, zero_session="local_zero")


def test_allow_cli_refuses_an_agent(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "owner_terminal_why", _agent)
    assert roundup.main(["allow", "--up-chain", "--until", "today"]) == 3
    assert "REFUSED" in capsys.readouterr().out and roundup.allow_state() is None


def test_fanout_ignores_other_tools(tmp_path, monkeypatch):
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "f.json")
    assert roundup.fanout_refusal({"tool_name": "Bash", "tool_input": {}}) is None


def _line(d):
    return json.dumps(d)


def test_msg_text_reads_claude_codex_and_plain_shapes():
    long = "z" * 50
    assert roundup._msg_text({"type": "assistant", "message": {"content": [{"type": "text", "text": long}]}}) == long
    assert roundup._msg_text({"payload": {"role": "assistant", "content": [{"type": "output_text", "text": long}]}}) == long
    assert roundup._msg_text({"payload": {"type": "agent_message", "message": long}}) == long
    assert roundup._msg_text({"role": "assistant", "content": long}) == long
    assert roundup._msg_text({"role": "user", "content": long}) == ""


def test_last_report_any_jsonl_and_sidecar(tmp_path):
    p = tmp_path / "rollout-1.jsonl"
    p.write_text(_line({"payload": {"role": "assistant", "content": [{"type": "output_text", "text": "a" * 60}]}}) + "\n"
                 + _line({"payload": {"role": "assistant", "content": [{"type": "output_text", "text": "b" * 60}]}}),
                 encoding="utf-8")
    assert roundup.last_report_any(p) == "b" * 60
    (tmp_path / "rollout-1.report.md").write_text("sidecar report", encoding="utf-8")
    assert roundup.last_report_any(p) == "sidecar report"           # a wrapper's sidecar wins


def test_last_report_any_unreadable_store_is_empty(tmp_path):
    db = tmp_path / "bob.db"
    db.write_bytes(b"\x00\x01")
    assert roundup.last_report_any(db) == "" and roundup.last_report_any(None) == ""


def test_gather_others_lists_other_providers_with_their_facts(tmp_path, monkeypatch):
    from fieldkit.tokens import rotate, session_cost as sc
    p = tmp_path / "kiro-1.jsonl"
    p.write_text(_line({"role": "assistant", "content": "k" * 60}), encoding="utf-8")

    class Fake:
        name = "kiro"

        def sessions(self):
            return [p]

    monkeypatch.setattr(sc, "adapters_for", lambda source: [Fake()])
    monkeypatch.setattr(rotate, "measure", lambda a, path: {"title": "Kiro job", "cwd": "C:/k", "calls": 3,
                                                           "last": "2026-12-06T10:00:00Z", "task": "do it", "prs": []})
    rows = roundup.gather_others("kiro", hours=24 * 365 * 5, now=time.time())
    assert rows[0]["provider"] == "kiro" and rows[0]["title"] == "Kiro job" and rows[0]["last_report"] == "k" * 60
    assert roundup._key(rows[0]) == "kiro1"


def test_epoch_accepts_numbers_and_iso():
    assert roundup._epoch(5) == 5.0 and roundup._epoch("2026-12-06T10:00:00Z") > 1.7e9 and roundup._epoch("x", 7) == 7


def test_a_refusal_names_the_targets_own_station_and_no_other():
    st = {"claude:b@H": {"host_session": "local_target_b"}, "claude:zero@H": {"host_session": "local_zero"}}
    line = roundup._fallback_line("local_target_b", st)
    assert "zero send --to claude:b@H TEXT" in line and "claude:zero@H" not in line
    unknown = roundup._fallback_line("local_nobody", st)
    assert "no net station" in unknown and "zero send" not in unknown
