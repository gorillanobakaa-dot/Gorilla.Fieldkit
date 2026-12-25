"""The station registry does not only grow (owner order 2026-12-23: old records "shouldn't be there. And we should have
workflows in place to clean that up"). Every hook call and every roll reads it; that day it held 3,220 stations. The
comms check moves a station that ended over two days ago to an archive; nothing is stopped and a station that calls
again gets its own record back. Windows and Linux alike (no system call)."""
import pytest

from fieldkit.zero import channels as ch
from fieldkit.zero import net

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


def test_a_station_silent_for_days_is_folded_and_leaves_the_alarm_but_zero_does_not():
    now = T0 + 10 * DAY
    hand = f"claude:99999999@{HOST}"
    registry(**{hand: (T0, {})})
    r = net.check(heal=False, now=now, inbox_add=lambda *a: None, board=False)
    assert {x["station"]: x["state"] for x in r["rows"]}[hand] == "ENDED"
    assert not any(x["state"] == "MISSING" and x["station"] == hand for x in r["rows"])
    assert hand in names()                                  # folded, never removed on time alone


def test_a_note_to_a_silent_zero_says_so_to_the_sender_and_once_to_the_owner():
    now = T0 + 20 * 3600
    registry()
    told = []
    r = net.send(f"claude:bbbbbbbb@{HOST}", "roadblock", to="zero", now=now)
    assert "NO PROOF OF A LIVE ZERO" in r["zero_silence"] and "20 h" in r["zero_silence"]
    for _ in range(2):
        net.check(heal=False, now=now + 3600, inbox_add=lambda *a: told.append(a), board=False)
    assert len([t for t in told if "unread" in t[0]]) == 1  # said once, not at every check
