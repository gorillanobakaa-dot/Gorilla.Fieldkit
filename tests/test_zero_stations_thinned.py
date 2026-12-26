"""The station registry does not only grow (owner order 2026-12-23: old records "shouldn't be there. And we should have
workflows in place to clean that up"). Every hook call and every roll reads it; that day it held 3,220 stations. The
comms check moves a station that ended over two days ago to an archive; nothing is stopped and a station that calls
again gets its own record back. Windows and Linux alike (no system call)."""
import pytest

from fieldkit.peers import unread_ledger
from fieldkit.zero import channels as ch
from fieldkit.zero import net, witness

T0 = 1_800_000_000.0
DAY = 24 * 3600
HOST = "HOSTA"
ZERO = f"claude:aaaaaaaa@{HOST}"
GEM = f"gemini:g1@{HOST}"
OLD = f"claude:cccccccc@{HOST}"
NEW = f"claude:dddddddd@{HOST}"


class FakeChannel:
    name, mode = "fake", "push"

    def push(self, entry, n):
        return [{"channel": self.name, "target": "x", "ok": True, "detail": "sent"}]


class FakeCable:
    def devices(self):
        return []

    def push(self, entry, n):
        return []


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path))
    monkeypatch.setattr(net, "machine", lambda: HOST)
    monkeypatch.setattr(net, "_key", lambda: None)
    monkeypatch.setattr(net.alive, "host_process", lambda *a, **k: {})
    monkeypatch.setattr(net, "ingest_cable", lambda *a, **k: 0)
    monkeypatch.setattr(ch, "default", lambda: [FakeChannel()])
    monkeypatch.setattr(ch, "Cable", lambda *a, **k: FakeCable())
    from fieldkit.autopilot import inbox, room
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "autopilot"))
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "autopilot" / "inbox")
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    return tmp_path


def registry(**last):
    """An open net with Zero, the 2IC and one record per name, each last heard at the given time."""
    n = net.open_net(ZERO, second=GEM, now=T0, env={"CLAUDE_CODE_SESSION_ID": "aaaaaaaa-1"})
    st = net.load_stations()
    for sid, (at, info) in last.items():
        net.renew(st, sid, net.load_net(), at, **info)
    net.save_stations(st)
    return n


def names():
    return set(net.load_stations()["stations"])


def test_the_comms_check_archives_a_station_that_ended_and_says_so():
    late = T0 + 8 * DAY
    registry(**{OLD: (T0, {"via": "hook"}), NEW: (late - DAY, {"via": "hook"})})
    st = net.load_stations()
    net.renew(st, ZERO, net.load_net(), late, via="hook")
    net.save_stations(st)
    r = net.check(heal=False, now=late, inbox_add=lambda *a: None, board=False)
    assert OLD not in names()                               # ended eight days ago: its record is gone from the file
    assert NEW in names() and ZERO in names()               # ended a day ago: still there
    assert "1 station record(s) moved to the archive: ended over 2 days ago" in r["events"]
    again = net.check(heal=False, now=late + 60, inbox_add=lambda *a: None, board=False)
    assert not [e for e in again["events"] if "archive" in e]     # nothing left to take: nothing said


def test_two_days_are_two_days():
    assert net.THIN_AFTER_S == 2 * DAY
    now = T0 + 30 * DAY
    registry(**{OLD: (now - 2 * DAY, {"via": "hook"}), NEW: (now - 2 * DAY + 60, {"via": "hook"})})
    st = net.load_stations()
    assert net.thin(st, {ZERO, GEM}, now) == [OLD]
    assert NEW in st["stations"]                            # a minute short of two days: it stays


def test_zero_the_2ic_and_a_station_with_an_open_order_stay_however_old():
    now = T0 + 60 * DAY
    busy, idle = f"claude:eeeeeeee@{HOST}", f"claude:ffffffff@{HOST}"
    registry(**{GEM: (T0, {"via": "hook"}), busy: (T0, {"via": "hook"}), idle: (T0, {"via": "hook"})})
    st = net.load_stations()
    st["stations"][GEM]["off"] = True                       # the 2IC said OFF: its record is still the net's
    st["stations"][busy]["order"] = {"id": "O-1", "text": "finish the port"}
    st["stations"][idle]["order"] = {"id": "O-2", "text": "done long ago", "closed": T0 + 5}
    assert net.thin(st, {ZERO, GEM}, now) == [idle]         # a closed order holds nobody
    assert {ZERO, GEM, busy} <= set(st["stations"])


def test_a_station_that_checks_in_by_hand_stays_until_it_says_off_or_is_proven_gone():
    now = T0 + 60 * DAY
    hand, off, ghost = f"codex:hand@{HOST}", f"codex:off@{HOST}", f"gemini:ghost@{HOST}"
    registry(**{hand: (T0, {"session": "known-session"}),          # a known session, not proven gone: its alarm stands
                off: (T0, {"session": "known-session", "off": True}),
                ghost: (T0, {})})                                  # no session, no process: proven gone
    st = net.load_stations()
    assert sorted(net.thin(st, {ZERO, GEM}, now)) == sorted([off, ghost])
    assert hand in st["stations"]


def test_a_station_that_calls_again_gets_its_record_back_and_hears_what_it_missed():
    late = T0 + 9 * DAY
    registry()
    net.checkin(OLD, now=T0, env={"CLAUDE_CODE_SESSION_ID": "cccccccc-1"})
    st = net.load_stations()
    net.renew(st, OLD, net.load_net(), T0, via="hook")      # the hook spoke for it, as for every desktop session
    net.renew(st, ZERO, net.load_net(), late, via="hook")
    net.save_stations(st)
    net.send(ZERO, "sent while it was away", to=OLD, now=late - DAY)
    net.check(heal=False, now=late, inbox_add=lambda *a: None, board=False)
    assert OLD not in names()
    back = net.checkin(OLD, now=late + 120, env={"CLAUDE_CODE_SESSION_ID": "cccccccc-1"})
    rec = net.load_stations()["stations"][OLD]
    assert rec["first"] == pytest.approx(T0) and net.state_of(rec, late + 121) == "UP"
    assert [e["text"] for e in back["pending"]] == ["sent while it was away"]          # nothing is lost
    net.send(ZERO, "sent after it came back", to=OLD, now=late + 200)
    assert [e["text"] for e in net.checkin(OLD, now=late + 300)["pending"]] == ["sent after it came back"]


def test_the_archive_keeps_a_month_and_a_broken_one_stops_nobody():
    now = T0 + 60 * DAY
    registry(**{OLD: (now - 40 * DAY, {"via": "hook"}), NEW: (now - 20 * DAY, {"via": "hook"})})
    st = net.load_stations()
    assert sorted(net.thin(st, {ZERO, GEM}, now)) == [OLD, NEW]
    st = {"stations": {f"claude:99999999@{HOST}": {"last": now - 3 * DAY, "off": True}}}
    net.thin(st, set(), now)                                # the next round lets go of what is over a month old
    assert sorted(net._archive()) == sorted([NEW, f"claude:99999999@{HOST}"])
    net._archive_path().write_text("[torn", encoding="utf-8")
    st = {"stations": {}}
    assert net.renew(st, NEW, {}, now)["first"] == now      # no archive to read: registered as new


def test_the_sitrep_says_who_is_on_the_net():
    """The line was missing from every sitrep: the station name was read as a record, and the error was swallowed."""
    from fieldkit.sitrep import gather
    registry(**{NEW: (T0, {"via": "hook"})})                # Zero has its own place in the line and is not counted
    got = gather.net(T0 + 1)
    assert got["zero"] == ZERO and got["stations"] == {"UP": 1}


def test_a_source_that_failed_is_named_and_github_is_not_said_twice():
    from fieldkit.sitrep import gather
    f = {"net": {"error": "x"}, "tidy": {"error": "y"}, "prs": {"error": "z"}, "ideas": [], "progress": {"text": "ok"}}
    said = gather.not_read(f, lambda key, names: names)
    assert said == [f"{gather.NAMES['net']}, {gather.NAMES['tidy']}"] and gather.not_read({}, None) == []
    assert all("{names}" in p["source_lost"] for p in gather.phrases().values())


HAND, FAR = f"codex:hand@{HOST}", "gemini:far@HOSTB"


def quiet_net(now):
    """A hand station with a known session and one on another computer, both silent for ten days, neither proven over;
    one the hook checked in (proven over); Zero and NEW alive."""
    registry(**{HAND: (T0, {"session": "known-session"}), FAR: (T0, {}), OLD: (now - DAY, {"via": "hook"}),
                NEW: (now, {"via": "hook"}), ZERO: (now, {"via": "hook"}), GEM: (now, {"via": "hook"})})


def test_a_station_silent_for_days_is_quiet_never_ended_and_keeps_its_one_alarm():
    now, box = T0 + 10 * DAY, []
    quiet_net(now)
    for t in (now, now + 60):
        r = net.check(heal=False, now=t, inbox_add=lambda *a: box.append(a), board=False)
    states = {x["station"]: x["state"] for x in r["rows"]}
    assert states[HAND] == states[FAR] == "QUIET" and states[OLD] == "ENDED" and states[NEW] == "UP"
    assert r["level"] == net.WARN and not r["unanswered"]      # neither lost nor an alarm at every check
    assert len(box) == 1 and "2 station(s) MISSING" in box[0][0]      # one line for both, once
    assert HAND in box[0][1] and FAR in box[0][1]
    assert {HAND, FAR} <= names()                              # folded, never removed on time alone
    assert "; 2 QUIET" in net.board_row(r["net"], r["rows"], now)


def test_the_quiet_alarm_is_tried_again_when_the_inbox_write_failed():
    now, box = T0 + 10 * DAY, []
    quiet_net(now)

    def broken(*a):
        raise OSError("disk full")
    net.check(heal=False, now=now, inbox_add=broken, board=False)
    net.check(heal=False, now=now + 60, inbox_add=lambda *a: box.append(a), board=False)
    assert len(box) == 1


def test_the_station_list_shows_the_living_first_and_counts_the_rest():
    now = T0 + 10 * DAY
    quiet_net(now)
    r = net.status(now=now)
    assert r["level"] == net.WARN
    text = "\n".join(net.status_lines(r))
    assert "2 silent over 2 days, not proven over: fieldkit zero status --all" in text
    assert "1 session(s) over, not listed: fieldkit zero status --all" in text
    assert HAND not in text and FAR not in text and OLD not in text
    everything = "\n".join(net.status_lines({**r, "everything": True}))
    assert HAND in everything and FAR in everything and OLD in everything
    assert everything.index(NEW) < everything.index(HAND)      # by name alone "codex:hand" would stand after "claude:"
    assert everything.index(NEW) < everything.index(OLD)       # "claude:cccc" sorts before "claude:dddd": the state decides


def test_a_roll_call_counts_the_quiet_stations_in_one_line():
    now = T0 + 10 * DAY
    quiet_net(now)
    r = net.roll(net.load_net(), now)
    assert {x["station"]: x["status"] for x in r["rows"]}[HAND] == "QUIET"
    assert net.roll_level(r["rows"]) == net.WARN and not r["unanswered"]
    out = "\n".join(net.roll_lines({**r, "rollcall": {"id": "R-1"}}))
    assert "2 silent over 2 days" in out and HAND not in out


def to_zero(now, text="roadblock"):
    return net.send(f"claude:bbbbbbbb@{HOST}", text, to="zero", now=now)


def test_a_note_to_a_silent_zero_says_so_to_the_sender_and_once_to_the_owner():
    now = T0 + 20 * 3600
    registry()
    told = []
    r = to_zero(now)
    assert "NO PROOF OF A LIVE ZERO" in r["zero_silence"] and "20 h" in r["zero_silence"]
    assert "read no note in the last 2 days" in r["zero_silence"]
    for t in (now + 60, now + 3600, now + 7200):
        net.check(heal=False, now=t, inbox_add=lambda *a: told.append(a), board=False)
    assert len([t for t in told if t[0] == unread_ledger.SEAT_TITLE]) == 1  # said once, not at every check


def test_an_idle_zero_that_is_proven_alive_is_not_called_unproven(monkeypatch):
    now = T0 + 20 * 3600
    registry()
    unread_ledger.register("net", "M-old", ZERO, "claude:x@HOSTA", "x", ts=now - 7300, now=now - 7300)
    unread_ledger.mark("M-old", "acked", by=ZERO, now=now - 7200)
    monkeypatch.setattr(net.alive, "proof", lambda *a: (False, "its process is running"))
    said = to_zero(now)["zero_silence"]
    assert said.startswith("Zero is alive but has written nothing for 20 h") and "NO PROOF" not in said
    assert "it last read a note 2 h ago" in said


def test_a_zero_that_holds_its_lease_or_another_addressee_adds_no_line():
    registry(**{NEW: (T0, {"via": "hook"})})
    assert to_zero(T0 + 60)["zero_silence"] == ""
    assert net.send(ZERO, "x", to=NEW, now=T0 + 90)["zero_silence"] == ""


def check_with_the_2ic_up(t):
    """One comms check with a 2IC that has just called, so a takeover is possible. -> who holds the seat after it."""
    st = net.load_stations()
    net.renew(st, GEM, net.load_net(), t)
    net.save_stations(st)
    assert net.state_of(net.load_stations()["stations"][GEM], t) == "UP"
    net.check(heal=False, now=t, inbox_add=lambda *a: None, board=False)
    return net.zero_of(net.load_net())


def test_silence_alone_moves_no_seat(monkeypatch):
    """G19.149: a Zero that wrote and read nothing for days is said to the sender and the owner, and keeps its seat,
    also when the 2IC is up and could take it. The last line is the control: with proof of death the seat moves."""
    monkeypatch.setattr(witness, "vote", lambda *a, **k: None)      # no third device is asked
    now = T0 + 5 * DAY
    registry()
    assert net.zero_of(net.load_net()) == ZERO
    assert "NO PROOF OF A LIVE ZERO" in to_zero(now)["zero_silence"]
    for t in (now + 60, now + 3600, now + DAY):
        assert check_with_the_2ic_up(t) == ZERO
    monkeypatch.setattr(net.alive, "proof", lambda *a: (True, "x"))
    assert check_with_the_2ic_up(now + DAY + 60) == GEM
