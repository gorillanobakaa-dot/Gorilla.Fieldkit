"""The station registry does not only grow (owner order 2026-12-23: old records "shouldn't be there. And we should have
workflows in place to clean that up"). Every hook call and every roll reads it; that day it held 3,220 stations, 1,801
of them not heard for over a week. The comms check takes out a station that ended over a week ago; nothing is stopped
and a station that calls again is registered anew. Windows and Linux alike (no system call)."""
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


def test_the_comms_check_takes_out_a_station_that_ended_over_a_week_ago_and_says_so():
    late = T0 + 8 * DAY
    registry(**{OLD: (T0, {"via": "hook"}), NEW: (late - 2 * DAY, {"via": "hook"})})
    st = net.load_stations()
    net.renew(st, ZERO, net.load_net(), late, via="hook")
    net.save_stations(st)
    r = net.check(heal=False, now=late, inbox_add=lambda *a: None, board=False)
    assert OLD not in names()                               # ended eight days ago: its record is gone from the file
    assert NEW in names() and ZERO in names()               # ended two days ago: still there
    assert "1 station record(s) taken out: ended over 7 days ago" in r["events"]
    again = net.check(heal=False, now=late + 60, inbox_add=lambda *a: None, board=False)
    assert not [e for e in again["events"] if "taken out" in e]     # nothing left to take: nothing said


def test_a_week_is_a_week():
    assert net.THIN_AFTER_S == 7 * DAY
    now = T0 + 30 * DAY
    registry(**{OLD: (now - 7 * DAY, {"via": "hook"}), NEW: (now - 7 * DAY + 60, {"via": "hook"})})
    st = net.load_stations()
    assert net.thin(st, {ZERO, GEM}, now) == [OLD]
    assert NEW in st["stations"]                            # a minute short of a week: it stays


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


def test_a_station_taken_out_registers_again_at_its_next_call_and_hears_from_then_on():
    late = T0 + 9 * DAY
    registry(**{OLD: (T0, {"via": "hook"})})
    st = net.load_stations()
    net.renew(st, ZERO, net.load_net(), late, via="hook")
    net.save_stations(st)
    net.send(ZERO, "sent while it was away", to=OLD, now=late - DAY)
    net.check(heal=False, now=late, inbox_add=lambda *a: None, board=False)
    assert OLD not in names()
    back = net.checkin(OLD, now=late + 120, env={"CLAUDE_CODE_SESSION_ID": "cccccccc-1"})
    rec = net.load_stations()["stations"][OLD]
    assert rec["first"] == late + 120 and net.state_of(rec, late + 121) == "UP"
    assert back["pending"] == []                            # the old note is the unread ledger's, not replayed here
    net.send(ZERO, "sent after it came back", to=OLD, now=late + 200)
    assert [e["text"] for e in net.checkin(OLD, now=late + 300)["pending"]] == ["sent after it came back"]
