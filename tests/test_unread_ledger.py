"""No note sent and forgotten (owner order 2026-12-10): every unread note has an owner and an age; read means acked
or answered; past a deadline it escalates to Zero, then the owner; the hook, sitrep check and archive/stop gate see
it. Windows and Linux alike (no system call)."""
import json
import time

import pytest

from fieldkit.peers import unread_ledger as ul
from fieldkit.zero import net

NOW = 2_000_000.0
ME = "claude:abcd1234@L15"
ZERO = "claude:zzzz9999@VAIO"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))    # an empty net log per test
    monkeypatch.delenv("FIELDKIT_UNREAD_ZERO_MIN", raising=False)
    monkeypatch.delenv("FIELDKIT_UNREAD_OWNER_MIN", raising=False)
    monkeypatch.setattr(ul, "current_zero", lambda: ZERO)
    monkeypatch.setattr(ul, "station_of_session", lambda sid, kind=None: f"claude:{sid[:8]}@L15")
    return tmp_path / "link"


def fake_log(monkeypatch, items):
    """items: entries; offsets are 1-based positions."""
    monkeypatch.setattr(net, "log_size", lambda: len(items))
    monkeypatch.setattr(net, "entries", lambda off=0: [(i + 1, e) for i, e in enumerate(items) if i >= off])


def test_register_gives_owner_and_age_and_is_idempotent():
    k = ul.register("net", "M-1", ME, ZERO, "hello", ts=NOW - 120, now=NOW)
    assert k and ul.register("net", "M-1", ME, ZERO, "hello", now=NOW) is None
    rows = ul.open_rows(ME)
    assert [(r["id"], r["owner"], ul.age_min(r, NOW)) for r in rows] == [("M-1", ME, 2)]


def test_note_to_oneself_or_nobody_is_not_a_row():
    assert ul.register("net", "M-1", ME, ME, "x", now=NOW) is None
    assert ul.register("net", "M-2", "", ME, "x", now=NOW) is None
    assert ul.open_rows() == []


def test_read_only_when_acked_or_answered():
    ul.register("net", "M-1", ME, ZERO, "x", now=NOW)
    ul.register("net", "M-1", "claude:other@L15", ZERO, "x", now=NOW)
    assert ul.mark("M-1", "acked", by=ME, now=NOW) == 1
    assert ul.open_rows(ME) == [] and len(ul.open_rows("claude:other@L15")) == 1
    with pytest.raises(ValueError):
        ul.mark("M-1", "seen")


def test_sync_net_ack_and_answer_close_rows(monkeypatch):
    items = [{"kind": "msg", "id": "M-1", "from": ZERO, "to": ME, "ts": NOW, "want_ack": True,
              "data": {"expect": [ME]}, "text": "do X"},
             {"kind": "msg", "id": "M-2", "from": ZERO, "to": ME, "ts": NOW, "want_ack": True,
              "data": {"expect": [ME]}, "text": "do Y"},
             {"kind": "msg", "id": "M-3", "from": ZERO, "to": ME, "ts": NOW, "text": "fyi, no ack wanted"}]
    fake_log(monkeypatch, items)
    open_ = ul.sync(NOW, cable_on=False)
    assert sorted(r["id"] for r in open_) == ["M-1", "M-2"]
    items += [{"kind": "ack", "id": "A", "from": ME, "ref": "M-1", "ts": NOW},
              {"kind": "msg", "id": "M-4", "from": ME, "to": ZERO, "ref": "M-2", "ts": NOW, "text": "done"}]
    fake_log(monkeypatch, items)
    assert ul.sync(NOW, cable_on=False) == []
    states = {r["id"]: r["state"] for r in ul.load()["notes"].values()}
    assert states == {"M-1": "acked", "M-2": "answered"}


def test_sync_is_incremental_and_skips_history(monkeypatch):
    items = [{"kind": "msg", "id": "OLD", "from": ZERO, "to": ME, "ts": NOW - ul.WINDOW_S - 1, "want_ack": True,
              "data": {"expect": [ME]}}]
    fake_log(monkeypatch, items)
    assert ul.sync(NOW, cable_on=False) == []
    assert ul.load()["meta"]["net_off"] == 1


def test_cable_note_owner_is_the_session_named_else_zero(home):
    inbox = home / "inbox"
    inbox.mkdir(parents=True)
    at = "2026-12-10 01:00:00"
    (inbox / "0001-message.json").write_text(json.dumps({"n": 1, "kind": "message", "to": "L15 inbox never",
                                                          "from_host": "vaio", "at": at, "text": "for you"}))
    (inbox / "0002-message.json").write_text(json.dumps({"n": 2, "kind": "message", "to": "any",
                                                          "from_host": "vaio", "at": at, "text": "anyone"}))
    (inbox / "0003-file.json").write_text(json.dumps({"n": 3, "kind": "file", "at": at}))
    from fieldkit.peers import link_inbox
    now = link_inbox.at_epoch({"at": at}) + 60
    rows = ul.sync(now, net_on=False)
    assert {(r["id"], r["owner"]) for r in rows} == {("#1", "L15 inbox never"), ("#2", ul.ZERO)}
    assert [r["id"] for r in ul.open_rows(ZERO)] == ["#2"]           # Zero dispatches "any"
    assert [r["id"] for r in ul.open_rows(ME, ids=["[L15] Inbox never forgotten"])] == []
    assert [r["id"] for r in ul.open_rows(ME, ids=["L15 inbox never forgotten"])] == ["#1"]


def test_escalates_once_to_zero_then_owner():
    ul.register("net", "M-1", ME, ZERO, "x", ts=NOW, now=NOW)
    told_zero, told_owner = [], []
    nz = lambda text: told_zero.append(text) or True                # noqa: E731
    io = lambda t, w, c: told_owner.append(w) or True                 # noqa: E731
    assert ul.escalate(NOW + 60, nz, io) == {"zero": [], "owner": []}
    s = ul.escalate(NOW + ul.zero_after_s(), nz, io)
    assert [r["id"] for r in s["zero"]] == ["M-1"] and not s["owner"] and "M-1" in told_zero[0]
    assert ul.escalate(NOW + ul.zero_after_s() + 5, nz, io)["zero"] == []          # once per stage
    s = ul.escalate(NOW + ul.owner_after_s(), nz, io)
    assert [r["id"] for r in s["owner"]] == ["M-1"] and len(told_owner) == 1


def test_failed_escalation_is_retried():
    ul.register("net", "M-1", ME, ZERO, "x", ts=NOW, now=NOW)
    later = NOW + ul.zero_after_s()
    assert ul.escalate(later, lambda t: False, lambda *a: True)["zero"] == []
    assert [r["id"] for r in ul.escalate(later, lambda t: True, lambda *a: True)["zero"]] == ["M-1"]


def test_acked_note_never_escalates():
    ul.register("net", "M-1", ME, ZERO, "x", ts=NOW, now=NOW)
    ul.mark("M-1", "answered", now=NOW)
    assert ul.escalate(NOW + ul.owner_after_s(), lambda t: True, lambda *a: True) == {"zero": [], "owner": []}


def test_deadlines_follow_the_environment(monkeypatch):
    monkeypatch.setenv("FIELDKIT_UNREAD_ZERO_MIN", "2")
    monkeypatch.setenv("FIELDKIT_UNREAD_OWNER_MIN", "nonsense")
    assert ul.zero_after_s() == 120 and ul.owner_after_s() == ul.OWNER_AFTER_MIN * 60


def test_sitrep_check_fails_while_unread():
    sid = "abcd1234-0000"
    assert ul.sitrep_problems(sid) == []
    ul.register("net", "M-1", ME, ZERO, "x", now=NOW)
    bad = ul.sitrep_problems(sid)
    assert len(bad) == 1 and bad[0].startswith("FAIL unread") and "M-1" in bad[0]
    ul.mark("M-1", now=NOW)
    assert ul.sitrep_problems(sid) == []


def test_archive_and_stop_refused_while_unread():
    call = {"tool_name": "mcp__ccd_session_mgmt__archive_session", "session_id": "abcd1234-0000",
            "tool_input": {"session_id": "self"}}
    assert ul.archive_refusal(call) is None
    ul.register("net", "M-1", ME, ZERO, "x", now=NOW)
    assert ul.archive_refusal(call).startswith("ARCHIVE REFUSED (UNREAD)")
    stop = dict(call, tool_name="mcp__ccd_session_mgmt__stop_session")
    assert ul.archive_refusal(stop).startswith("STOP REFUSED (UNREAD)")
    assert ul.archive_refusal(dict(call, tool_name="Bash")) is None
    other = dict(call, tool_input={"session_id": "local_x"})
    assert ul.archive_refusal(other, records={"local_x": {"cliSessionId": "abcd1234-0000"}})


def test_the_archive_gate_lets_a_broadcast_pass_but_the_stop_gate_does_not():
    call = {"tool_name": "mcp__ccd_session_mgmt__archive_session", "session_id": "abcd1234-0000",
            "tool_input": {"session_id": "self"}}
    ul.register("net", "M-1", ME, ZERO, "all", now=NOW)
    d = ul.load()
    d["notes"][next(iter(d["notes"]))]["broadcast"] = True
    ul.save(d)
    assert ul.archive_refusal(call) is None                                       # a broadcast never holds an archive
    stop = dict(call, tool_name="mcp__ccd_session_mgmt__stop_session")
    assert ul.archive_refusal(stop).startswith("STOP REFUSED (UNREAD)")           # but a stop still waits for it


def test_archive_gate_fails_closed(monkeypatch):
    monkeypatch.setattr(ul, "open_rows", lambda *a, **k: 1 / 0)
    call = {"tool_name": "x__archive_session", "session_id": "abcd1234", "tool_input": {}}
    assert ul.archive_refusal(call).startswith("REFUSED (UNREAD)")


def test_hook_lines_show_the_station_its_notes(monkeypatch):
    monkeypatch.setattr(ul, "sync_if_due", lambda now=None: None)
    ul.register("net", "M-1", ME, ZERO, "please answer", now=NOW)
    lines = ul.hook_lines({"session_id": "abcd1234-0000"})
    assert lines[0].startswith("UNREAD: 1 note(s) for you") and "M-1" in lines[1]
    assert ul.hook_lines({"session_id": "eeeeeeee-0000"}) == []


def test_cli_check_exit_codes(capsys, monkeypatch):
    monkeypatch.setattr(ul, "sync", lambda now=None, **k: ul.open_rows())
    assert ul.main(["check", "--station", ME]) == 0
    ul.register("net", "M-1", ME, ZERO, "x", now=NOW)
    assert ul.main(["check", "--station", ME]) == 3
    assert ul.main(["ack", "M-1"]) == 0
    assert ul.main(["check", "--station", ME]) == 0
    assert ul.main(["ack", "M-404"]) == 3                       # an id that names nothing is a finding, not silence
    assert "NO NOTE with id M-404" in capsys.readouterr().out


def test_bare_cable_numbers_ack_and_unknown_ids_are_named(capsys, monkeypatch):
    """Zero, 2026-12-10: `ack 1117 1122 ...` with bare numbers silently ignored 8 of 11 ids."""
    monkeypatch.setattr(ul, "sync", lambda now=None, **k: ul.open_rows())
    for n in ("#1117", "#1122", "#1130"):
        ul.register("cable", n, ME, "VAIO", "x", now=NOW)
    assert ul.main(["ack", "1117", "#1122", "1130", "9999"]) == 3
    out = capsys.readouterr().out
    assert out.startswith("3 row(s) marked acked") and "NO NOTE with id 9999" in out
    assert ul.open_rows() == []
    assert ul.main(["ack", "1117"]) == 1                        # known, already read: nothing changed, nothing unknown


def test_note_to_zero_alias_belongs_to_whoever_is_zero():
    ul.register("net", "M-9", "zero@L15", ME, "split agreed", now=NOW)
    assert [r["owner"] for r in ul.open_rows()] == [ul.ZERO]
    assert [r["id"] for r in ul.open_rows(ZERO)] == ["M-9"] and ul.open_rows(ME) == []


def test_finish_reason_is_one_sentence_or_none():
    sid = "abcd1234-0000"
    assert ul.finish_reason(sid) is None
    ul.register("net", "M-1", ME, ZERO, "x", now=NOW)
    r = ul.finish_reason(sid)
    assert r.startswith("unread: 1 note(s)") and "M-1" in r


def test_broadcasts_and_old_notes_never_block_an_archive_but_a_new_direct_note_does():
    ul.register("net", "M-1", ME, ZERO, "all", now=NOW)
    d = ul.load()
    d["notes"][next(iter(d["notes"]))]["broadcast"] = True
    ul.save(d)
    ul.register("net", "M-2", ME, ZERO, "old", ts=NOW - 100, now=NOW)
    ul.register("net", "M-3", ME, ZERO, "new", ts=NOW + 50, now=NOW)
    rows = ul.open_rows(ME, zero=ZERO)
    block, stale = ul.blocking(rows, NOW)
    assert [r["id"] for r in block] == ["M-3"] and sorted(r["id"] for r in stale) == ["M-1", "M-2"]
    assert [r["id"] for r in ul.blocking(rows, None)[0]] == ["M-2", "M-3"]


def test_net_broadcast_is_marked_when_synced(monkeypatch):
    from fieldkit.zero import net
    ent = {"kind": "msg", "want_ack": True, "id": "M-b", "from": ZERO, "to": "*", "ts": NOW, "text": "hi",
           "data": {"expect": [ME]}}
    monkeypatch.setattr(net, "log_size", lambda: 10)
    monkeypatch.setattr(net, "entries", lambda off: [(10, ent)])
    d = {"notes": {}, "meta": {}}
    ul._sync_net(d, NOW)
    assert next(iter(d["notes"].values())).get("broadcast") is True


# ---- P104: notes to a station proven gone are retired; age alone never retires one

def _stations(monkeypatch, recs):
    monkeypatch.setattr(net, "load_stations", lambda: {"stations": recs, "meta": {}})


def test_note_to_proven_gone_station_is_retired(monkeypatch):
    gone = "claude:dead0001@L15"
    ul.register("net", "M-1", gone, ZERO, "x", ts=NOW - 5, now=NOW)
    _stations(monkeypatch, {gone: {"lease_until": NOW - 10 * 3600, "ttl": 1800}})
    monkeypatch.setattr(net.alive, "proof", lambda st, rec, here: (True, "its process is gone"))
    assert ul.sync(NOW, net_on=False, cable_on=False) == []
    assert ul.load()["notes"][f"net|M-1|{gone}"]["state"] == "retired"


@pytest.mark.parametrize("proof,rec", [
    ((None, "other computer"), {"lease_until": NOW - 10 * 3600, "ttl": 1800}),      # unknown is not dead
    ((False, "running"), {"lease_until": NOW - 10 * 3600, "ttl": 1800}),            # alive but silent
    ((True, "gone"), {"lease_until": NOW + 600, "ttl": 1800}),                       # lease still holds
    ((True, "gone"), {"lease_until": NOW - 10 * 3600, "ttl": 1800, "off": True}),
])
def test_no_proof_no_retire(monkeypatch, proof, rec):
    st = "claude:live0001@L15"
    ul.register("net", "M-1", st, ZERO, "x", ts=NOW - 100 * 3600, now=NOW)       # very old: age alone is no proof
    _stations(monkeypatch, {st: rec})
    monkeypatch.setattr(net.alive, "proof", lambda s, r, h: proof)
    assert len(ul.sync(NOW, net_on=False, cable_on=False)) == 1


def test_unknown_station_and_zero_role_are_kept(monkeypatch):
    ul.register("net", "M-1", "claude:nobody1@L15", ZERO, "x", now=NOW)
    ul.register("net", "M-2", "zero@L15", "claude:aaaa@L15", "x", now=NOW)
    _stations(monkeypatch, {})
    monkeypatch.setattr(net.alive, "proof", lambda s, r, h: (True, "gone"))
    assert len(ul.sync(NOW, net_on=False, cable_on=False)) == 2


def test_zero_backlog_never_blocks_an_archive():
    """I-88: notes owned by the Zero role are stale for the archive gate, a note to the session itself still blocks."""
    ul.register("net", "M-z", "zero@VAIO", ME, "backlog", ts=NOW + 10, now=NOW)
    ul.register("net", "M-me", ZERO, "claude:other@L15", "direct", ts=NOW + 10, now=NOW)
    rows = ul.open_rows(None)
    block, stale = ul.blocking(rows, NOW)
    assert [r["id"] for r in block] == ["M-me"] and [r["id"] for r in stale] == ["M-z"]


def test_list_shows_each_note_once_not_once_per_owner(capsys):
    today = time.time()             # the list verb syncs on the real clock, and a note unread for a week is closed
    for o in ("claude:a@L15", "claude:b@L15", "claude:c@L15"):
        ul.register("net", "M-bc", o, ME, "all", now=today)
    ul.register("net", "M-2", "claude:a@L15", ME, "one", now=today)
    assert len(ul.collapse(ul.open_rows())) == 2
    ul.main(["list"])
    out = capsys.readouterr().out
    assert out.count("M-bc") == 1 and "+2 more owners" in out


def test_a_kept_file_answer_is_never_changed_by_the_caller_that_got_it(tmp_path):
    import os
    from fieldkit.core import filecache
    f = tmp_path / "a.json"
    f.write_text('{"n": [1]}', encoding="utf-8")
    os.utime(f, (1_000_000, 1_000_000))                             # an old file: its time and size are enough
    filecache.load(f, json.loads)
    filecache.load(f, json.loads)["n"].append(2)
    assert filecache.load(f, json.loads) == {"n": [1]}


def test_a_note_to_zero_stays_open_when_every_station_is_proven_gone(monkeypatch):
    from fieldkit.peers import unread_ledger as ul
    from fieldkit.zero import net
    monkeypatch.setattr(net, "load_stations", lambda: {})
    d = {"notes": {"a": {"state": ul.OPEN, "owner": ul.ZERO}, "b": {"state": ul.OPEN, "owner": "claude:gone@X"}}}
    assert ul._retire_gone(d, 5.0, proof=lambda *a: True) == 1
    assert d["notes"]["a"]["state"] == ul.OPEN and d["notes"]["b"]["state"] == ul.RETIRED


def test_machine_chatter_is_put_away_in_one_write(monkeypatch):
    for n in range(3):
        ul.register("net", f"M-{n}", ME, ZERO, "NET1 {frame", now=NOW)
    ul.register("net", "M-9", ME, ZERO, "a real note", now=NOW)
    saves, real = [], ul.save
    monkeypatch.setattr(ul, "save", lambda d: saves.append(1) or real(d))
    assert [r["id"] for r in ul.mine("abcd1234")] == ["M-9"]
    assert len(saves) == 1 and [r["id"] for r in ul.open_rows(ME)] == ["M-9"]


# ---------------------------------------------------------------- notes to the seat (G19.149, 2026-12-25)

def seat_notes(*ages_min):
    for n, age in enumerate(ages_min):
        ul.register("net", f"M-{n}", ZERO if n % 2 else "zero@L15", ME, "roadblock", ts=NOW - 60 * age, now=NOW)


def test_a_note_to_a_gone_zero_is_not_closed_but_said_to_the_owner(monkeypatch):
    """2026-12-25: 28 notes to Zero's station were closed as station-gone within minutes, so no deadline saw them."""
    seat_notes(5, 20)
    ul.register("net", "M-gone", "claude:dead0001@L15", ME, "x", ts=NOW - 5, now=NOW)
    lapsed = {"lease_until": NOW - 10 * 3600, "ttl": 1800}
    _stations(monkeypatch, {ZERO: lapsed, "claude:dead0001@L15": lapsed})
    monkeypatch.setattr(net.alive, "proof", lambda s, r, h: (True, "its process is gone"))
    assert {r["id"] for r in ul.sync(NOW, net_on=False, cable_on=False)} == {"M-0", "M-1"}
    told = []
    assert [r["id"] for r in ul.escalate_seat(NOW, lambda *a: told.append(a))] == ["M-1"] and len(told) == 1


def test_a_backlog_to_zero_is_one_line_even_when_its_oldest_note_is_acked():
    seat_notes(50, 40, 30)
    told = []
    io = lambda *a: told.append(a)                                    # noqa: E731
    assert len(ul.escalate_seat(NOW, io)) == 3
    ul.mark("M-0", "acked", now=NOW)
    assert ul.escalate_seat(NOW + 60, io) == [] and ul.escalate(NOW + 7200, lambda t: True, io)["owner"] == []
    assert len(told) == 1 and "3 note(s) to Zero" in told[0][1]


@pytest.mark.parametrize("answer", ["raises", False])
def test_a_line_for_the_owner_that_was_not_written_is_tried_again(answer):
    seat_notes(20)

    def broken(*a):
        if answer == "raises":
            raise OSError("disk full")
        return answer
    assert ul.escalate_seat(NOW, broken) == []
    assert len(ul.escalate_seat(NOW + 60, lambda *a: True)) == 1


def test_broadcasts_and_frames_to_zero_are_no_line_for_the_owner():
    ul.register("net", "M-f", ZERO, ME, "NET1 {frame", ts=NOW - 3600, now=NOW)
    ul.register("net", "M-b", ZERO, ME, "to all", ts=NOW - 3600, now=NOW)
    d = ul.load()
    d["notes"][f"net|M-b|{ZERO}"]["broadcast"] = True
    ul.save(d)
    assert ul.escalate_seat(NOW, lambda *a: True) == []


def test_the_line_reaches_the_owner_inbox_not_only_the_agents_ledger(tmp_path, monkeypatch):
    from fieldkit.autopilot import inbox
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "autopilot"))
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "autopilot" / "inbox")
    seat_notes(20)
    assert len(ul.escalate_seat(NOW)) == 1
    assert [i["title"] for i in inbox.items("open")] == [ul.SEAT_TITLE]


def test_a_broadcast_row_of_the_zero_role_is_never_retired_by_the_proof(monkeypatch):
    from fieldkit.peers import unread_ledger as ul
    from fieldkit.zero import net
    monkeypatch.setattr(net, "load_stations", lambda: {})
    row = {"state": ul.OPEN, "owner": ul.ZERO, "broadcast": True}
    assert not ul.to_the_seat(row, "")                 # the case: not a note to the seat, so only the owner test keeps it
    d = {"notes": {"a": row}}
    assert ul._retire_gone(d, 5.0, proof=lambda *a: True) == 0 and row["state"] == ul.OPEN


def test_g19_245_a_bare_ack_leaves_a_slot_alarm_open(tmp_path, monkeypatch):
    from fieldkit.github import alarmladder
    monkeypatch.setattr(alarmladder, "_dir", lambda d=None: tmp_path / "ladder")
    alarmladder.told("slots-idle", "SLOTS IDLE (keeper): a job slot is free", "M-0001", 1000.0)
    lines = []
    ul._ladder(["M-0001"], "", lines.append)
    assert any("ALARM STAYS OPEN" in x for x in lines)
    lines.clear()
    ul._ladder(["M-0001"], "G12.3", lines.append)
    assert not lines


def test_g19_266_a_failed_owner_write_leaves_one_event_line_with_the_age(tmp_path, monkeypatch):
    monkeypatch.setattr(ul, "store_path", lambda: tmp_path / "unread" / "notes.json")
    seat_notes(20)
    assert ul.escalate_seat(NOW, lambda *a: (_ for _ in ()).throw(OSError("disk full"))) == []
    import json
    lines = (tmp_path / "unread" / "seat-events.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1, "the lost wake is one event line, never silent"
    ev = json.loads(lines[0])
    assert ev["event"] == "seat-owner-write-failed" and ev["notes"] >= 1 and "disk full" in ev["error"]
    assert ev["oldest_min"] >= 0


def test_g19_266_a_note_raised_to_the_owner_keeps_waking_and_a_second_is_named(tmp_path, monkeypatch):
    monkeypatch.setattr(ul, "store_path", lambda: tmp_path / "unread" / "notes.json")
    seat_notes(20)
    added = []
    assert ul.escalate_seat(NOW, lambda *a: added.append(a) or True)
    woken = []
    assert ul.rewake_seat(NOW, lambda t: woken.append(t) or True), "an owner-marked note wakes Zero again"
    assert woken and "STILL UNREAD" in woken[0]
    assert ul.rewake_seat(NOW, lambda t: woken.append(t) or True) == [], "once per hour"
    assert ul.rewake_seat(NOW + 7200, lambda t: woken.append(t) or True), "and again the next hour"
    assert ul.escalate_seat(NOW + 7200, lambda *a: added.append(a) or True) == []
    assert len(added) == 1, "the one owner item is never repeated"


def test_an_acked_request_stays_tracked_until_an_action_names_it():
    """G19.555 step 5: ack of a note that asks marks it asks_open; --did (or answer) ends it; a plain note never counts."""
    ul.register("net", "M-ask", ME, ZERO, "please fetch run 5", ts=NOW - 600, now=NOW)
    ul.register("net", "M-fyi", ME, ZERO, "all quiet here", ts=NOW - 600, now=NOW)
    assert ul.mark(["M-ask", "M-fyi"], "acked") == 2
    pend = ul.asks_open(now=NOW)
    assert [(r["id"], r["age_minutes"]) for r in pend] == [("M-ask", 10)]
    assert ul.mark("M-ask", "acked") == 0 and ul.asks_open(now=NOW)      # a second bare ack changes nothing
    assert ul.mark("M-ask", "acked", did="G19.555") == 1 and ul.asks_open(now=NOW) == []
