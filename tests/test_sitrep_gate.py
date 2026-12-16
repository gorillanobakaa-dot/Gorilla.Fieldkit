"""No archive without a checked sitrep shown in chat (owner, 2026-11-25)."""
import json
import time
from datetime import datetime, timezone

import pytest

from fieldkit import cli, sitrep
from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import permanence
from fieldkit.lifecycle import sitrepgate as gate

T0 = 1_800_000_000.0
SID = "aaaaaaaa-1111"
OTHER = "bbbbbbbb-2222"
REPORT = sitrep.example()
HEAD = gate.headline(REPORT)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "_dir", lambda: tmp_path / "sitrep")


def entry(kind, content, at):
    iso = datetime.fromtimestamp(at, timezone.utc).isoformat()
    return {"type": kind, "timestamp": iso, "message": {"content": content}}


def say(text, at):
    return entry("assistant", [{"type": "text", "text": text}], at)


def tool(name, at, **ti):
    return entry("assistant", [{"type": "tool_use", "name": name, "input": ti}], at)


def transcript(tmp_path, *rows, sid=SID):
    f = tmp_path / (sid + ".jsonl")
    f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(f)


def call(tp, target="self"):
    return {"tool_name": "mcp__ccd_session_mgmt__archive_session", "session_id": SID,
            "tool_input": {"session_id": target}, "transcript_path": tp}


def checked(at, ok=True, sid=SID):
    gate.record(sid, REPORT, ok, now=at)


def test_checked_and_shown_report_passes(tmp_path):
    assert HEAD
    checked(T0 + 2)
    tp = transcript(tmp_path, entry("user", "go", T0), tool("Edit", T0 + 1, file_path="/r/a.py"),
                    say("**" + HEAD + "**", T0 + 3))
    assert gate.archive_refusal(call(tp)) is None
    assert gate.archive_refusal(dict(call(tp), tool_name="Bash")) is None


def test_a_last_message_that_is_itself_a_passing_report_counts(tmp_path):
    assert sitrep.check(REPORT)["ok"]
    tp = transcript(tmp_path, entry("user", "go", T0), say(REPORT, T0 + 3))
    assert gate.archive_refusal(call(tp)) is None


def test_missing_report_is_refused(tmp_path):
    tp = transcript(tmp_path, entry("user", "go", T0), say("done", T0 + 3))
    why = gate.archive_refusal(call(tp))
    assert why.startswith("ARCHIVE REFUSED (SITREP)") and "no checked sitrep" in why
    assert "sitrep template --lang ro" in why and "sitrep check" in why


def test_stale_report_is_refused(tmp_path):
    checked(T0 + 2)
    changed = transcript(tmp_path, entry("user", "go", T0), tool("Bash", T0 + 5, command="git commit -m x"),
                         say(HEAD, T0 + 6))
    assert "code changed" in gate.archive_refusal(call(changed))
    later = transcript(tmp_path, entry("user", "go", T0), entry("user", "more", T0 + 5), say(HEAD, T0 + 6))
    assert "earlier turn" in gate.archive_refusal(call(later))
    book = transcript(tmp_path, entry("user", "go", T0),
                      tool("Edit", T0 + 5, file_path="/r/state/coordination/PLAN.md"),
                      entry("user", [{"type": "tool_result"}], T0 + 6), say(HEAD, T0 + 7))
    assert gate.archive_refusal(call(book)) is None


def test_failing_sitrep_is_refused(tmp_path):
    checked(T0 + 1)
    checked(T0 + 2, ok=False)
    tp = transcript(tmp_path, entry("user", "go", T0), say(HEAD, T0 + 3))
    assert "FAILED" in gate.archive_refusal(call(tp))


def test_report_not_shown_is_refused(tmp_path):
    checked(T0 + 2)
    tp = transcript(tmp_path, entry("user", "go", T0), say("archiving now", T0 + 3))
    assert "not shown" in gate.archive_refusal(call(tp))


def test_archiving_another_session_needs_that_sessions_report(tmp_path, monkeypatch):
    mine = transcript(tmp_path, entry("user", "go", T0), say("working", T0 + 1))   # the archiver showed no report
    theirs = transcript(tmp_path, entry("user", "go", T0), say(HEAD, T0 + 3), sid=OTHER)
    monkeypatch.setattr(permanence, "transcript_for", lambda sid: theirs if sid == OTHER else None)
    recs = {"local_x": {"cliSessionId": OTHER}}
    why = gate.archive_refusal(call(mine, "local_x"), records=recs)
    assert why and "no checked sitrep" in why
    checked(T0 + 2, sid=OTHER)
    assert gate.archive_refusal(call(mine, "local_x"), records=recs) is None
    assert "cannot be found" in gate.archive_refusal(call(mine, "local_nope"), records={})


def test_unreadable_evidence_refuses_and_the_router_uses_the_gate(tmp_path):
    assert "could not read" in gate.archive_refusal(call(str(tmp_path / "gone.jsonl")))
    tp = transcript(tmp_path, entry("user", "go", T0), say("done", T0 + 3))
    assert "SITREP" in toolrouter._sitrep(call(tp))


def test_sitrep_check_records_for_the_gate(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SID)
    f = tmp_path / "SITREP.md"
    f.write_text(REPORT, encoding="utf-8")
    assert cli.main(["sitrep", "check", str(f)]) == 0
    assert "recorded for the archive gate" in capsys.readouterr().out
    now = time.time()                              # `sitrep check` records the real clock, so the turn must too
    tp = transcript(tmp_path, entry("user", "go", now - 60), say(HEAD, now))
    assert gate.archive_refusal(call(tp)) is None


def test_a_report_shown_earlier_in_the_same_turn_counts(tmp_path):
    """Unhobbling item 7 (Zero, 2026-12-11): the report was printed, then a short line, then archive: still shown."""
    checked(T0 + 2)
    tp = transcript(tmp_path, entry("user", "go", T0), say(REPORT, T0 + 3),
                    entry("user", [{"type": "tool_result"}], T0 + 4), say("archiving now", T0 + 5))
    assert gate.archive_refusal(call(tp)) is None


def test_a_gathered_ask_has_one_decide_and_no_question_mark():
    from fieldkit.sitrep import gather
    assert gather.ask_title("Decide: should a red main still block every push?") == \
        "should a red main still block every push"
    f = {"hours": 24, "tasks": {"error": "x"}, "prs": [], "builds": [], "net": [], "watchers": [], "ideas": [],
         "defects": {"open": 0}, "inbox": [{"n": 433, "title": "Decide: should a red main still block every push?"}]}
    text = gather.build_text(f)
    assert "Decide: should a red main still block every push (inbox [433])." in text
    assert "Decide: Decide:" not in text


def test_report_shown_before_a_compaction_summary_still_counts(tmp_path):
    """A compacted session starts with a user-role summary and system reminders: they are no new turn."""
    t0 = 1_800_000_000
    tp = transcript(tmp_path,
                    entry("user", "start", t0), say(REPORT, t0 + 5),
                    entry("user", [{"type": "text", "text": "<system-reminder>hook context</system-reminder>"}], t0 + 6),
                    entry("user", "This session is being continued from a previous conversation...", t0 + 7))
    checked(t0 + 3)
    assert gate.archive_refusal(call(tp)) is None


def test_report_shown_after_a_compaction_summary_counts(tmp_path):
    """P115: the report printed AFTER the compaction summary is what the gate must read (drain session 56ee4b59)."""
    t0 = 1_800_000_000
    tp = transcript(tmp_path,
                    entry("user", "start", t0), say("working", t0 + 5),
                    entry("user", "This session is being continued from a previous conversation...", t0 + 6),
                    say(REPORT, t0 + 8))
    checked(t0 + 7)
    assert gate.archive_refusal(call(tp)) is None


def test_archiving_another_session_counts_the_archivers_own_report(tmp_path):
    t0 = 1_800_000_000
    tp = transcript(tmp_path, entry("user", "go", t0), say(REPORT, t0 + 5))
    checked(t0 + 3)
    assert gate.archive_refusal(call(tp, target="local_other"), records={"local_other": {"cliSessionId": "other-1"}}) is None


def test_the_archivers_own_report_does_not_archive_an_unfinished_session(tmp_path, monkeypatch):
    # G8.7 (owner 2026-12-16): the coordinator's checked report counts only for a FINISHED target
    from fieldkit.lifecycle import finishgate
    t0 = 1_800_000_000
    tp = transcript(tmp_path, entry("user", "go", t0), say(REPORT, t0 + 5))
    checked(t0 + 3)
    seen = []
    monkeypatch.setattr(finishgate, "reasons", lambda sid: seen.append(sid) or ["its job state file is stale"])
    why = gate.archive_refusal(call(tp, target="local_other"), records={"local_other": {"cliSessionId": "other-1"}})
    assert why and "job state file is stale" in why
    assert seen == ["other-1"]                       # the gate asked about the target, not the archiver


def test_the_owners_archive_order_in_this_turn_passes_and_is_logged(tmp_path, monkeypatch):
    # owner 2026-12-13: "Da, arhivează toate" was refused three times because the targets never printed a report
    theirs = transcript(tmp_path, entry("user", "go", T0), say("done", T0 + 3), sid=OTHER)   # no report there
    monkeypatch.setattr(permanence, "transcript_for", lambda sid: theirs if sid == OTHER else None)
    recs = {"local_x": {"cliSessionId": OTHER}}
    ordered = transcript(tmp_path, entry("user", "Da, arhivează toate", T0), say("ok", T0 + 1))
    assert gate.archive_refusal(call(ordered, "local_x"), records=recs) is None
    log = (tmp_path / "sitrep" / "owner-orders.jsonl").read_text(encoding="utf-8")
    assert '"target": "local_x"' in log and "arhivează toate" in log


@pytest.mark.parametrize("typed", ["Arhivez toate?", "nu arhiva nimic", "don't archive these", "yes, go on"])
def test_a_question_a_negation_or_no_archive_word_is_no_order(tmp_path, monkeypatch, typed):
    theirs = transcript(tmp_path, entry("user", "go", T0), say("done", T0 + 3), sid=OTHER)
    monkeypatch.setattr(permanence, "transcript_for", lambda sid: theirs if sid == OTHER else None)
    tp = transcript(tmp_path, entry("user", typed, T0), say("ok", T0 + 1))
    why = gate.archive_refusal(call(tp, "local_x"), records={"local_x": {"cliSessionId": OTHER}})
    assert why and "no checked sitrep" in why


def test_an_order_from_an_earlier_turn_does_not_count(tmp_path, monkeypatch):
    theirs = transcript(tmp_path, entry("user", "go", T0), say("done", T0 + 3), sid=OTHER)
    monkeypatch.setattr(permanence, "transcript_for", lambda sid: theirs if sid == OTHER else None)
    tp = transcript(tmp_path, entry("user", "archive them all", T0), say("ok", T0 + 1),
                    entry("user", "now fix the build", T0 + 5), say("ok", T0 + 6))
    assert "no checked sitrep" in gate.archive_refusal(call(tp, "local_x"), records={"local_x": {"cliSessionId": OTHER}})
