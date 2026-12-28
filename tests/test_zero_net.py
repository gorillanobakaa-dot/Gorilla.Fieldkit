"""fieldkit zero / fieldkit net (2026-10-26, owner: "0 has been established the military way ... time syn, comms
check the whole shebang that makes a network stay alive"): every verb, with fake channels, a fake cable and a fixed
clock. Nothing here touches a real session, the cable or the scheduler."""
import io
import json
import time

import pytest

from fieldkit.zero import channels as ch
from fieldkit.zero import clock, net, schedule

INGEST = net.ingest_cable
CABLE = ch.Cable
T0 = 1_800_000_000.0
HOST = "HOSTA"
ZERO = f"claude:aaaaaaaa@{HOST}"
TWO = f"claude:bbbbbbbb@{HOST}"
GEM = f"gemini:g1@{HOST}"
SIT = {"job": "zero net", "state": "working", "branch": "feat/zero-net", "waiting": "-", "not_verified": "live VAIO",
       "shared": "-"}
SIT4 = dict(SIT, started="fix the zero net", done="wrote the tool", now="running its tests", left="open the PR")


class FakeChannel:
    name, mode = "fake", "push"

    def __init__(self, ok=True):
        self.sent, self.ok = [], ok

    def push(self, entry, n):
        self.sent.append(entry)
        return [{"channel": self.name, "target": "x", "ok": self.ok, "detail": "sent" if self.ok else "down"}]


class FakeCable:
    def __init__(self, devices=(), answers=None):
        self._devices, self.answers, self.pushed = list(devices), answers or {}, []

    def devices(self):
        return self._devices

    def hello(self, d):
        return self.answers.get(d, {"ok": False, "error": "refused"})

    def push(self, entry, n):
        self.pushed.append(entry)
        return [{"channel": "cable", "target": d, "ok": True, "detail": "stored there"} for d in self._devices]


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path))
    monkeypatch.setattr(net, "machine", lambda: HOST)
    monkeypatch.setattr(net, "_key", lambda: None)
    monkeypatch.setattr(net.alive, "host_process", lambda *a, **k: {})   # a run inside an agent records nothing
    monkeypatch.setattr(net, "ingest_cable", lambda *a, **k: 0)
    monkeypatch.setattr(ch, "default", lambda: [FakeChannel()])
    monkeypatch.setattr(ch, "Cable", lambda *a, **k: FakeCable())
    # nothing a test does may reach the owner's real inbox, link home or room (2026-10-26: 78 test items in the
    # owner's inbox from a sibling suite); every place is a tmp folder, and the guard test below proves it
    from fieldkit.autopilot import inbox, room
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "autopilot"))
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "autopilot" / "inbox")
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    return tmp_path


def opened(**kw):
    return net.open_net(ZERO, now=T0, env={"CLAUDE_CODE_SESSION_ID": "aaaaaaaa-1"}, **kw)


# ---------------------------------------------------------------- identity

def test_station_id_comes_from_the_session_then_as_then_shell():
    assert net.station_id(env={"CLAUDE_CODE_SESSION_ID": "413702f5-1fed"}, host="H") == "claude:413702f5@H"
    assert net.station_id("gemini:x", env={"CLAUDE_CODE_SESSION_ID": "413702f5"}, host="H") == "gemini:x@H"
    assert net.station_id("opencode:a@VAIO", env={}, host="H") == "opencode:a@VAIO"
    assert net.station_id(env={"USERNAME": "u"}, host="H") == "shell:u@H"
    assert net.hook_station("aaaaaaaa-zz", host=HOST) == ZERO
    assert net.kind_of(GEM) == "gemini" and net.machine_of(GEM) == HOST


# ---------------------------------------------------------------- open / establish

def test_open_establishes_zero_with_epoch_1_and_announces(tmp_path):
    fake = FakeChannel()
    r = net.open_net(ZERO, second=TWO, name="command post", channels=[fake], now=T0, env={})
    assert r["net"]["epoch"] == 1 and net.zero_of(r["net"]) == ZERO
    assert r["net"]["2ic"]["station"] == TWO
    assert fake.sent and fake.sent[0]["kind"] == "open"
    assert "Zero has been established" in (tmp_path / "net-log.jsonl").read_text(encoding="utf-8")
    assert net.load_stations()["stations"][ZERO]["lease_until"] == T0 + 30 * 60


def test_a_second_zero_is_refused_split_brain():
    opened()
    with pytest.raises(net.Refused, match="split-brain"):
        net.open_net(TWO, now=T0 + 1)


def test_reopen_by_zero_keeps_the_epoch_and_close_then_open_raises_it():
    opened()
    assert net.open_net(ZERO, interval=5, now=T0 + 1, env={})["net"]["epoch"] == 1
    assert net.load_net()["interval_min"] == 5
    net.close_net(ZERO, channels=[FakeChannel()], now=T0 + 2)
    assert net.load_net()["net"] == "closed"
    assert net.open_net(TWO, now=T0 + 3, env={})["net"]["epoch"] == 2       # an epoch is never reused


def test_status_without_a_net_says_not_established():
    r = net.status(now=T0)
    assert not r["established"] and r["level"] == net.NONET
    assert net.status_lines(r)[0].startswith("ZERO NOT ESTABLISHED")


# ---------------------------------------------------------------- fencing / handover

def test_only_zero_hands_over_and_a_stale_epoch_is_refused(monkeypatch):
    from fieldkit import plan                       # the relief learns where the harness plan stands
    monkeypatch.setattr(plan, "line", lambda *a, **k: "PLAN: phase 3. X: open R2")
    opened(second=TWO)
    with pytest.raises(net.Refused, match="not Zero"):
        net.handover(GEM, to=TWO, now=T0 + 1)
    with pytest.raises(net.Refused, match="stale epoch"):
        net.handover(ZERO, to=TWO, epoch=7, now=T0 + 1)
    r = net.handover(ZERO, to=TWO, epoch=1, channels=[FakeChannel()], now=T0 + 1)
    assert r["net"]["epoch"] == 2 and net.zero_of(r["net"]) == TWO and r["previous"] == ZERO
    assert r["entry"]["text"].endswith(". PLAN: phase 3. X: open R2")
    assert r["net"]["2ic"] is None                       # the 2IC became Zero: no 2IC left
    with pytest.raises(net.Refused, match="not Zero"):     # the old Zero can no longer act
        net.rollcall(ZERO, now=T0 + 2)


def die(station):
    """Proof of death (I-60): the process recorded at its check-in is one no computer has."""
    st = net.load_stations()
    st["stations"][station].update(pid=2 ** 31 - 2, pid_start=1.0)
    net.save_stations(st)


def test_the_2ic_assumes_only_when_zero_is_missing():
    opened(second=TWO)
    die(ZERO)
    with pytest.raises(net.Refused, match="not MISSING"):
        net.handover(TWO, assume=True, now=T0 + 60)
    with pytest.raises(net.Refused, match="only the named 2IC"):     # nobody else, however late
        net.handover(GEM, assume=True, now=T0 + 3 * 3600)
    r = net.handover(TWO, assume=True, channels=[FakeChannel()], now=T0 + 30 * 60 * 2 + 1)
    assert net.zero_of(r["net"]) == TWO and "2IC assumed" in r["entry"]["text"]


def test_with_no_2ic_named_no_station_assumes_even_from_a_dead_zero():
    opened()                                                        # no 2IC named
    die(ZERO)
    late = T0 + 3 * 3600
    st = net.load_stations()
    net.renew(st, GEM, net.load_net(), late - 10)
    net.save_stations(st)
    with pytest.raises(net.Refused, match="only the named 2IC"):
        net.handover(GEM, assume=True, channels=[FakeChannel()], now=late)
    assert net.zero_of(net.load_net()) == ZERO


def test_a_rotated_zero_leaves_a_pending_handover_its_relief_takes():
    opened()
    assert net.on_rotate("bbbbbbbb-other", now=T0) == ""            # not Zero: nothing
    line = net.on_rotate("aaaaaaaa-1", now=T0 + 5)
    assert "handover --take" in line and net.load_net()["handover_pending"]["from"] == ZERO
    relief = f"claude:cccccccc@{HOST}"
    r = net.handover(relief, take=True, channels=[FakeChannel()], now=T0 + 10, env={})
    assert net.zero_of(r["net"]) == relief and r["net"]["epoch"] == 2 and "handover_pending" not in r["net"]
    with pytest.raises(net.Refused, match="no handover is pending"):
        net.handover(GEM, take=True, now=T0 + 11)


def test_a_stale_pending_handover_is_refused():
    opened()
    net.on_rotate("aaaaaaaa-1", now=T0)
    with pytest.raises(net.Refused, match="no handover is pending"):
        net.handover(TWO, take=True, now=T0 + net.PENDING_TTL_S + 1)


# ---------------------------------------------------------------- leases

@pytest.mark.parametrize("dt,state,m", [(-60, "UP", 0), (0, "UP", 0), (1, "SILENT", 1), (1799, "SILENT", 1),
                                        (1800, "MISSING", 2), (3600, "MISSING", 3)])
def test_lease_states_from_the_ttl(dt, state, m):
    rec = {"lease_until": T0, "ttl": 1800}                          # dt counts from the end of the lease
    assert net.misses(rec, T0 + dt) == m
    assert net.state_of(rec, T0 + dt) == state


def test_signed_off_station_is_off():
    assert net.state_of({"lease_until": 0, "ttl": 1, "off": True}, T0) == "OFF"


# ---------------------------------------------------------------- checkin / sitrep

def test_checkin_without_a_net_says_not_established():
    assert net.checkin(GEM, now=T0, env={})["established"] is False


def test_sitrep_format_is_enforced():
    assert net.check_sitrep(SIT)["state"] == "WORKING"
    with pytest.raises(ValueError, match="missing: waiting on"):
        net.check_sitrep(dict(SIT, waiting=""))
    with pytest.raises(ValueError, match="state"):
        net.check_sitrep(dict(SIT, state="busy"))
    with pytest.raises(ValueError, match="one plain line"):
        net.check_sitrep(dict(SIT, job="x" * 301))


def test_rollcall_answer_late_and_missing():
    opened()
    net.checkin(GEM, now=T0, env={})
    net.checkin(TWO, now=T0 - 3 * 3600, env={"GEMINI_SESSION_ID": "two-session"})   # a known session, heard long ago: MISSING by now (one with no session and no process is dropped as gone)
    r = net.rollcall(ZERO, channels=[FakeChannel()], now=T0 + 10)
    assert set(r["expect"]) == {GEM, TWO}
    rows = {x["station"]: x["status"] for x in net.roll(net.load_net(), T0 + 20)["rows"]}
    assert rows == {GEM: "PENDING", TWO: "MISSING"}
    c = net.checkin(GEM, sitrep=SIT4, now=T0 + 30, env={})
    assert c["entry"]["ref"] == r["entry"]["id"]                         # answers the open roll call by itself
    assert any(e["kind"] == "rollcall" for e in c["pending"])
    rr = net.roll(net.load_net(), T0 + 40)
    got = {x["station"]: x for x in rr["rows"]}
    assert got[GEM]["status"] == "ANSWERED" and got[GEM]["sitrep"]["branch"] == "feat/zero-net"
    assert net.roll_level(rr["rows"]) == net.ALARM
    # a station that never answers is LATE after the deadline
    net.checkin(f"opencode:x@{HOST}", now=T0 + 40, env={})
    r2 = net.rollcall(ZERO, answer=1, channels=[FakeChannel()], now=T0 + 50)
    late = {x["station"]: x["status"] for x in net.roll(net.load_net(), T0 + 50 + 61)["rows"]}
    assert late[f"opencode:x@{HOST}"] == "LATE" and r2["entry"]["kind"] == "rollcall"


def test_roll_lists_unregistered_and_cable_with_no_station():
    opened()
    found = [{"station": f"claude:dddddddd@{HOST}", "kind": "claude", "via": "room", "detail": "transcript"},
             {"station": "*@VAIO", "kind": "cable", "via": "cable", "detail": "cable peer VAIO"}]
    rows = {x["station"]: x["status"] for x in net.roll(net.load_net(), T0, found)["rows"]}
    assert rows[f"claude:dddddddd@{HOST}"] == "UNREGISTERED" and rows["*@VAIO"] == "NO STATION"


def test_checkin_on_the_far_computer_goes_back_over_the_cable(monkeypatch):
    opened()
    cab = FakeCable(["HOSTA"])
    r = net.checkin("claude:eeeeeeee@VAIO", sitrep=SIT, now=T0, env={}, cable=cab)
    assert cab.pushed and cab.pushed[0]["kind"] == "checkin" and r["remote"][0]["ok"]
    r2 = net.checkin(GEM, now=T0, env={}, cable=cab)                  # same computer as Zero: not sent
    assert r2["remote"] == [] and len(cab.pushed) == 1


# ---------------------------------------------------------------- messages, acks, discipline, quiet hours

def test_message_wants_an_ack_is_retried_then_listed_undelivered():
    opened()
    net.checkin(GEM, now=T0, env={})
    fake = FakeChannel()
    m = net.send(ZERO, "hold all pushes", channels=[fake], now=T0)["entry"]
    assert m["want_ack"] and m["data"]["expect"] == [GEM]
    assert [u["entry"]["id"] for u in net.unacked(net.load_net(), T0)] == [m["id"]]
    for i in range(1, 5):                                            # GEM never checks in again: never acks
        net.check(heal=False, channels=[fake], now=T0 + i * 400, board=False)
    r = net.check(heal=False, channels=[fake], now=T0 + 3000, board=False)
    assert r["undelivered"] and r["undelivered"][0]["id"] == m["id"]
    assert sum(1 for e in fake.sent if e["id"] == m["id"]) == 1 + net.DEFAULTS["retries"]   # first send + retries


def test_checkin_delivers_and_acks_so_no_retry():
    opened()
    net.checkin(GEM, now=T0, env={})
    m = net.send(ZERO, "status?", channels=[FakeChannel()], now=T0 + 1)["entry"]
    c = net.checkin(GEM, now=T0 + 2, env={})
    assert m["id"] in c["acked"]
    assert net.unacked(net.load_net(), T0 + 3) == []
    again = net.checkin(GEM, now=T0 + 4, env={})                         # seen once, never shown again
    assert again["pending"] == [] and again["acked"] == []


def test_net_discipline_rate_limit_and_flash():
    opened()
    for i in range(net.DEFAULTS["per_minute"]):
        net.send(ZERO, f"m{i}", channels=[FakeChannel()], now=T0 + i)
    over = net.send(ZERO, "one more", channels=[FakeChannel()], now=T0 + 10)   # G19.274: queued, never refused
    assert over["queued"] == 1
    assert net.send(ZERO, "urgent", flash=True, channels=[FakeChannel()], now=T0 + 11)["entry"]["data"]["flash"]


def test_quiet_hours_hold_routine_traffic_not_command_traffic(monkeypatch):
    opened(quiet="00:00-23:59")
    fake = FakeChannel()
    r = net.send(ZERO, "routine", channels=[fake], now=T0)
    assert not fake.sent and "held" in r["pushed"][0]["detail"]
    net.send(ZERO, "flash", flash=True, channels=[fake], now=T0 + 1)
    net.rollcall(ZERO, channels=[fake], now=T0 + 2)
    assert [e["kind"] for e in fake.sent] == ["msg", "rollcall"]


@pytest.mark.parametrize("q,hh,mm,want", [("23:00-07:00", 23, 30, True), ("23:00-07:00", 6, 59, True),
                                          ("23:00-07:00", 7, 0, False), ("09:00-17:00", 12, 0, True),
                                          ("09:00-17:00", 8, 59, False), ("", 3, 0, False)])
def test_quiet_window(q, hh, mm, want):
    t = time.mktime((2026, 10, 26, hh, mm, 0, 0, 0, -1))
    assert net._quiet({"quiet": q}, t) is want


# ---------------------------------------------------------------- the net log

def test_log_is_hash_chained_and_a_changed_line_is_found(tmp_path):
    opened()
    net.checkin(GEM, now=T0, env={})
    net.send(ZERO, "x", channels=[FakeChannel()], now=T0)
    v = net.verify()
    assert v["ok"] and v["lines"] >= 3
    p = tmp_path / "net-log.jsonl"
    lines = p.read_text(encoding="utf-8").splitlines()
    lines[1] = lines[1].replace(GEM, "claude:evil@X")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    v = net.verify()
    assert not v["ok"] and any("chain broken" in x for x in v["problems"])


def test_log_is_signed_with_the_cable_key_and_a_forged_mac_is_found(monkeypatch, tmp_path):
    monkeypatch.setattr(net, "_key", lambda: b"k" * 32)
    opened()
    v = net.verify()
    assert v["ok"] and v["signed"] == v["lines"] == 1
    p = tmp_path / "net-log.jsonl"
    e = json.loads(p.read_text(encoding="utf-8"))
    e["mac"] = "0" * 64
    p.write_text(json.dumps(e) + "\n", encoding="utf-8")
    assert any("bad signature" in x for x in net.verify()["problems"])


def test_seq_numbers_run_one_by_one():
    opened()
    for i in range(3):
        net.ack(GEM, f"M-{i}", now=T0 + i)
    assert [e["seq"] for _, e in net.entries()] == [1, 2, 3, 4]


# ---------------------------------------------------------------- the comms check

def test_check_flags_silent_then_inbox_on_the_second_miss_once(tmp_path):
    (tmp_path / "PLAN.md").write_text("# plan\n\n## Board (x)\n\n| Session | Job | State | Next |\n|---|---|---|---|\n"
                                      "| other | row | x | y |\n", encoding="utf-8")
    opened()
    net.checkin(GEM, now=T0, env={"GEMINI_SESSION_ID": "known-session"})
    box = []
    add = lambda *a: box.append(a)                                   # noqa: E731
    r = net.check(heal=False, now=T0 + 1801, inbox_add=add)
    assert {x["station"]: x["state"] for x in r["rows"]}[GEM] == "SILENT" and not box
    assert r["level"] == net.WARN                                    # SILENT (Zero too) is a warning, not yet an alarm
    plan = (tmp_path / "PLAN.md").read_text(encoding="utf-8")
    assert net.BOARD_KEY in plan and "SILENT" in plan and "| other | row | x | y |" in plan
    net.check(heal=False, now=T0 + 3601, inbox_add=add)
    net.check(heal=False, now=T0 + 3700, inbox_add=add)
    assert len([b for b in box if GEM in b[0]]) == 1                 # once per lease, not every check
    misses = [e for _, e in net.entries() if e["kind"] == "miss" and e["to"] == GEM]
    assert [e["data"]["misses"] for e in misses] == [1, 2]
    net.check(heal=False, now=T0 + 2 * 1800 + 1801, inbox_add=add)     # the third miss: known already, not written
    assert len([1 for _, e in net.entries() if e["kind"] == "miss" and e["to"] == GEM]) == 2


def test_an_ended_hook_station_is_logged_once_and_never_reaches_the_inbox():
    """2026-10-25..27: 59 of 83 inbox items were 'station MISSING' for Claude sessions that had simply ended. A
    station only the hook checked in is ENDED after two missed leases: one log line, no inbox item, no alarm. A
    station that checks in by hand, Zero and the 2IC still go to the inbox."""
    opened(second=GEM)
    net.hook_line(hook_call("aaaaaaaa-1"), "UserPromptSubmit", now=T0 + 61)     # Zero, renewed by the hook too
    net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0)          # TWO: checked in by the hook only
    other = f"gemini:hand@{HOST}"
    net.checkin(other, now=T0, env={"GEMINI_SESSION_ID": "known-session"})
    net.checkin(GEM, now=T0, env={"GEMINI_SESSION_ID": "known-session"})
    box = []
    add = lambda *a: box.append(a)                                   # noqa: E731
    for t in (T0 + 3601, T0 + 5401, T0 + 9000):
        r = net.check(heal=False, now=t, inbox_add=add, board=False)
    rows = {x["station"]: x["state"] for x in r["rows"]}
    assert rows[TWO] == "ENDED" and rows[other] == "MISSING" and rows[GEM] == "MISSING" and rows[ZERO] == "IDLE"
    assert net.load_stations()["stations"][ZERO]["via"] == "hook"
    assert not [b for b in box if TWO in b[0]]
    assert [b for b in box if other in b[0]] and [b for b in box if GEM in b[0]]
    assert len([e for _, e in net.entries() if e["kind"] == "miss" and e["to"] == TWO and "ENDED" in e["text"]]) == 1
    net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0 + 9100)    # it came back: UP again
    assert {x["station"]: x["state"] for x in net.check(heal=False, now=T0 + 9101, inbox_add=add,
                                                          board=False)["rows"]}[TWO] == "UP"


def test_check_without_a_net():
    assert net.check(heal=False, now=T0)["level"] == net.NONET


def test_check_revives_a_dead_cable():
    opened()
    cab = FakeCable(["VAIO"])
    called = []
    r = net.check(heal=True, classify=lambda d: False, now=T0 + 1, cable=cab, reviver=lambda d: called.append(d) or 0, board=False)
    assert called == ["VAIO"] and r["links"][0]["revived"] and "REVIVED" in r["links"][0]["detail"]
    r = net.check(heal=True, classify=lambda d: False, now=T0 + 2, cable=cab, reviver=lambda d: 3, board=False)
    assert r["level"] == net.ALARM and not r["links"][0].get("revived")
    r = net.check(heal=False, now=T0 + 3, cable=FakeCable(["VAIO"], {"VAIO": {"ok": True}}), board=False)
    assert r["links"][0]["ok"] and r["level"] == net.OK


@pytest.fixture
def linkhome_off(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))


def test_a_peer_that_is_off_is_off_not_lost_and_is_not_retried(linkhome_off):
    from fieldkit.peers import link_off
    opened()
    cab, asked = FakeCable(["VAIO"]), []
    r = net.check(now=T0 + 1, cable=cab, classify=lambda d: asked.append(d) or True, board=False)
    assert r["links"][0]["off"] and r["level"] != net.ALARM and link_off.is_off("VAIO")
    r = net.check(now=T0 + 2, cable=cab, classify=lambda d: asked.append(d) or True, board=False)
    assert asked == ["VAIO"] and r["links"][0]["off"]                        # the ladder ran once, not at every check
    net.check(now=T0 + 3, cable=FakeCable(["VAIO"], {"VAIO": {"ok": True}}), board=False)
    assert not link_off.is_off("VAIO")                                       # it answered: no longer off
    r = net.check(now=T0 + 4, cable=cab, classify=lambda d: False, board=False)
    assert not r["links"][0].get("off") and r["level"] == net.ALARM          # silent but not provably off: lost


def test_the_comms_check_does_not_revive_the_cable_unless_asked():
    opened()
    called = []
    r = net.check(now=T0 + 1, cable=FakeCable(["VAIO"]), classify=lambda d: False,
                  reviver=lambda d: called.append(d) or 0, board=False)
    assert called == [] and r["level"] == net.ALARM


def test_board_row_is_replaced_not_duplicated(tmp_path):
    p = tmp_path / "PLAN.md"
    p.write_text("## Board\n\n| a | b |\n|---|---|\n| keep | me |\n", encoding="utf-8")
    assert net.write_board(net.BOARD_KEY + " one |", p) == "written"
    assert net.write_board(net.BOARD_KEY + " one |", p) == "unchanged"
    assert net.write_board(net.BOARD_KEY + " two |", p) == "written"
    t = p.read_text(encoding="utf-8")
    assert t.count(net.BOARD_KEY) == 1 and "two" in t and "| keep | me |" in t
    assert net.write_board("x", tmp_path / "none.md") == "no board"


# ---------------------------------------------------------------- the cable: store-and-forward

def test_ingest_cable_takes_a_far_checkin_once_and_a_higher_epoch(monkeypatch):
    monkeypatch.setattr(net, "ingest_cable", INGEST)                  # the real one, not the fixture's no-op
    opened()
    far = {"kind": "checkin", "id": "E-far1", "from": "claude:eeeeeeee@VAIO", "to": ZERO, "data": {"sitrep": SIT},
           "epoch": 1}
    assert net.ingest_cable([(5, far)], now=T0) == 1
    assert net.ingest_cable([(5, far)], now=T0) == 0                  # idempotent: the same id once
    assert net.load_stations()["stations"]["claude:eeeeeeee@VAIO"]["via"] == "cable"
    assert net.load_stations()["meta"]["cable_since"] == 5
    stale = {"kind": "handover", "id": "E-old", "from": "x@VAIO", "epoch": 0,
             "data": {"net": {"epoch": 0, "zero": {"station": "x@VAIO"}}}}
    net.ingest_cable([(6, stale)], now=T0)
    assert net.zero_of(net.load_net()) == ZERO
    brain = {"kind": "open", "id": "E-sb", "from": "y@VAIO", "epoch": 1,
             "data": {"net": {"net": "open", "epoch": 1, "zero": {"station": "y@VAIO"}}}}
    net.ingest_cable([(7, brain)], now=T0)
    assert net.zero_of(net.load_net()) == ZERO
    assert any(e["kind"] == "refused" and "split-brain" in e.get("text", "") for _, e in net.entries())
    newer = {"kind": "handover", "id": "E-new", "from": "y@VAIO", "epoch": 2,
             "data": {"net": {"net": "open", "epoch": 2, "zero": {"station": "y@VAIO", "machine": "VAIO"}}}}
    net.ingest_cable([(8, newer)], now=T0)
    n = net.load_net()
    assert net.zero_of(n) == "y@VAIO" and n["epoch"] == 2 and "mirror_of" in n


def test_envelope_round_trip_through_a_stamped_link_note():
    e = {"kind": "rollcall", "id": "R-1", "from": ZERO, "text": "report"}
    text = "[FROM WINDOWS #12] " + ch.envelope(e)
    assert ch.parse_envelope(text) == e
    assert ch.parse_envelope("[FROM LINUX #3] hello") is None
    assert ch.parse_envelope("NET1 {broken") is None


def test_inbox_items_reads_only_net_notes():
    items = [{"n": 1, "text": "plain note", "from_host": "VAIO"},
             {"n": 2, "text": "[FROM LINUX #4] " + ch.envelope({"kind": "ack", "id": "E-1", "ref": "M-1"}),
              "from_host": "VAIO"}]
    got = ch.inbox_items(0, inbox=lambda w, s: items)
    assert got == [(2, {"kind": "ack", "id": "E-1", "ref": "M-1", "via": "cable", "from_host": "VAIO"})]


# ---------------------------------------------------------------- channels

def test_opencode_channel_pushes_to_every_live_session():
    sent = []
    c = ch.OpenCode(sessions=lambda: [{"name": "a"}, {"name": "b"}],
                    send=lambda n, t, as_name: sent.append((n, t)) or {"ok": n == "a", "error": "busy"})
    r = c.push({"kind": "rollcall", "id": "R-9"}, {"zero": {"station": ZERO}, "epoch": 1})
    assert [x["ok"] for x in r] == [True, False] and "checkin --ref R-9" in sent[0][1]
    assert "--as opencode:a" in sent[0][1]


def test_cable_channel_not_paired_is_said():
    c = CABLE(household=lambda: {})
    assert c.push({"kind": "msg", "id": "M-1"}, {})[0]["detail"].startswith("not paired")


def test_cable_channel_sends_the_envelope_to_each_device():
    calls = []
    c = CABLE(household=lambda: {"me": "A", "devices": [{"name": "A"}, {"name": "VAIO"}]},
                 call=lambda req, device, **k: calls.append((req, device)) or {"ok": True})
    r = c.push({"kind": "msg", "id": "M-1"}, {})
    assert r[0]["ok"] and calls[0][1] == "VAIO" and calls[0][0]["text"].startswith(ch.NET1)


def test_one_dead_channel_never_silences_the_others():
    class Boom:
        name = "boom"

        def push(self, e, n):
            raise OSError("pipe gone")
    fake = FakeChannel()
    out = net._push({"kind": "open"}, {}, [Boom(), fake], T0)
    assert out[0]["ok"] is False and "pipe gone" in out[0]["detail"] and fake.sent


def test_human_lines_tell_the_station_what_to_run():
    n = {"zero": {"station": ZERO}, "epoch": 3}
    assert "Zero has been established" in ch.human({"kind": "open", "id": "E"}, n)
    assert "fieldkit zero ack M-1 --did WHAT" in ch.human({"kind": "msg", "id": "M-1", "want_ack": True, "from": ZERO, "text": "x"}, n)
    assert "Zero is now" in ch.human({"kind": "handover", "id": "E"}, n)


# ---------------------------------------------------------------- the hook rider

def hook_call(sid, event="UserPromptSubmit"):
    return {"session_id": sid, "cwd": "C:/x", "hook_event_name": event}


def test_hook_is_silent_without_a_net():
    # the machine tag line (peers/machine.py) is said once per session, net or no net; nothing of the net's own
    assert net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0).startswith("MACHINE: ")
    assert net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0) == ""


def test_hook_checks_a_new_session_in_and_shows_its_traffic_once():
    opened()
    r = net.rollcall(ZERO, channels=[FakeChannel()], now=T0 + 1)
    line = net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0 + 2)
    assert f"you are station {TWO}" in line and f"ROLL CALL {r['entry']['id']}" in line
    assert net.load_stations()["stations"][TWO]["via"] == "hook"
    assert net.hook_line(hook_call("bbbbbbbb-1", "PostToolUse"), "PostToolUse", now=T0 + 3) == ""
    net.send(ZERO, "direct", to=TWO, channels=[FakeChannel()], now=T0 + 4)
    line = net.hook_line(hook_call("bbbbbbbb-1", "PostToolUse"), "PostToolUse", now=T0 + 5)
    assert "direct" in line
    assert any(e["kind"] == "ack" and e["from"] == TWO for _, e in net.entries())


def test_hook_renews_the_lease_at_most_once_a_minute():
    opened()
    net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0)
    net.hook_line(hook_call("bbbbbbbb-1", "PostToolUse"), "PostToolUse", now=T0 + 30)
    assert net.load_stations()["stations"][TWO]["last"] == T0
    net.hook_line(hook_call("bbbbbbbb-1", "PostToolUse"), "PostToolUse", now=T0 + 61)
    assert net.load_stations()["stations"][TWO]["last"] == T0 + 61


def test_a_hook_call_inside_the_lease_rewrites_nothing(monkeypatch):
    """C6: every tool call rewrote net-stations.json although nothing in it had changed."""
    opened()
    net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0)
    saved = []
    real = net.save_stations
    monkeypatch.setattr(net, "save_stations", lambda st: (saved.append(1), real(st)))
    net.hook_line(hook_call("bbbbbbbb-1", "PreToolUse"), "PreToolUse", now=T0 + 30)
    assert saved == []
    net.hook_line(hook_call("bbbbbbbb-1", "PreToolUse"), "PreToolUse", now=T0 + 61)    # the lease is renewed
    assert saved == [1] and net.load_stations()["stations"][TWO]["last"] == T0 + 61


def test_the_net_is_read_from_its_json_cache_until_net_yaml_changes(monkeypatch):
    """C6: importing the YAML parser was ~16 ms of every tool call."""
    import sys
    opened()
    first = net.load_net()
    assert (net.coord() / "NET.cache.json").is_file()
    monkeypatch.setitem(sys.modules, "yaml", None)                  # any import of yaml now fails
    assert net.load_net() == first
    monkeypatch.undo()
    n = dict(first, epoch=first["epoch"] + 7, note="a longer file than before")
    net.save_net(n)
    assert net.load_net()["epoch"] == first["epoch"] + 7            # a changed file is parsed again


def test_hook_tells_zero_once_per_change_which_stations_went_quiet():
    opened()
    net.checkin(GEM, now=T0, env={})
    later = T0 + 1801
    a = net.hook_line(hook_call("aaaaaaaa-1"), "UserPromptSubmit", now=later)
    assert f"{GEM} SILENT" in a
    b = net.hook_line(hook_call("aaaaaaaa-1"), "UserPromptSubmit", now=later + 5)
    assert "SILENT" not in b


def test_hook_never_raises(monkeypatch):
    monkeypatch.setattr(net, "load_net", lambda: 1 / 0)
    assert "NET" not in net.hook_line(hook_call("x"), "UserPromptSubmit")
    assert net.hook_line(hook_call("x"), "UserPromptSubmit") == ""


def test_room_hook_carries_the_net(monkeypatch, tmp_path, capsys):
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    opened()
    room.hook(io.StringIO(json.dumps(hook_call("bbbbbbbb-1"))))
    out = json.loads(capsys.readouterr().out)
    assert "Zero is" in out["hookSpecificOutput"]["additionalContext"]


# ---------------------------------------------------------------- time

def test_clock_levels_and_skew_from_the_round_trip():
    assert clock.level(0.5) == "OK" and clock.level(-2.5) == "WARN" and clock.level(31) == "STOP"
    assert clock.level(None) == "WARN"
    ticks = iter([100.0, 100.2])
    r = clock.skew(lambda: {"ok": True, "time": 103.1}, now=lambda: next(ticks))
    assert r["ok"] and abs(r["skew"] - 3.0) < 1e-9 and clock.level(r["skew"]) == "WARN"
    r = clock.skew(lambda: {"ok": False, "error": "refused"}, now=lambda: 1.0)
    assert not r["ok"] and r["skew"] is None


def test_clock_check_worst_wins(monkeypatch):
    monkeypatch.setattr(clock, "local", lambda run=None: {"synced": True, "detail": "ok", "fix": ""})
    r = clock.check(["VAIO"], lambda d: {"ok": True, "time": time.time() + 45})
    assert r["level"] == "STOP" and "VAIO" in "\n".join(clock.lines(r))
    monkeypatch.setattr(clock, "local", lambda run=None: {"synced": False, "detail": "CMOS", "fix": "w32tm"})
    assert clock.check([], None)["level"] == "WARN"


# ---------------------------------------------------------------- schedule

def test_schedule_plans_are_the_owner_s_own_context_and_reversible(tmp_path):
    w = schedule.plan("win32", python="C:/py/python.exe", root=tmp_path, state=tmp_path)
    assert w[0][0] == "write-utf16" and "InteractiveToken" in w[0][2] and "LeastPrivilege" in w[0][2]
    assert "PT15M" in w[0][2] and "net check --scheduled" in w[0][2]
    assert w[1][1][:3] == ["schtasks", "/Create", "/TN"]
    lx = schedule.plan("linux", python="/usr/bin/python3", root=tmp_path, home=tmp_path)
    assert "OnCalendar=*:0/15" in lx[1][2] and lx[-1][1][-1] == "fieldkit-net.timer"
    assert schedule.remove_plan("win32")[0][1][:2] == ["schtasks", "/Delete"]
    assert schedule.plan("sunos") == []


def test_schedule_apply_writes_and_runs(tmp_path):
    ran = []

    class R:
        returncode, stdout, stderr = 0, "", ""
    steps = [("write", tmp_path / "a" / "x.timer", "t"), ("run", ["true"]), ("rm", tmp_path / "a" / "x.timer")]
    assert schedule.apply(steps, run=lambda argv, **k: ran.append(argv) or R(), say=lambda s: None) == 0
    assert ran == [["true"]] and not (tmp_path / "a" / "x.timer").exists()


# ---------------------------------------------------------------- the command line

def run(argv, capsys):
    rc = net.main(argv)
    return rc, capsys.readouterr()


@pytest.mark.parametrize("level,word", [(net.OK, "OK"), (net.WARN, "WARN"), (net.ALARM, "ALARM")])
def test_comms_check_names_every_level(level, word, monkeypatch, capsys, tmp_path):
    """2026-12-20: with a station MISSING the check crashed (IndexError) instead of saying ALARM."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "aaaaaaaa-1")
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    run(["establish", "--name", "command post", "--2ic", "claude:bbbbbbbb"], capsys)
    real = net.check
    over = [{"station": f"claude:{i:08d}@{HOST}", "state": "ENDED", "last": 1.0} for i in range(3)]

    def check(**kw):
        row = real(**kw)
        return {**row, "level": level, "rows": row["rows"] + over}
    monkeypatch.setattr(net, "check", check)
    rc, out = run(["check"], capsys)
    assert rc == level and out.out.startswith(f"COMMS CHECK {word}:")
    assert "3 session(s) over, not listed" in out.out and "claude:00000001@" not in out.out


def test_cli_alias_words_reach_the_same_verbs(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "aaaaaaaa-1")
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))        # no household: the real cable is never touched
    rc, out = run([], capsys)
    assert rc == net.NONET and "ZERO NOT ESTABLISHED" in out.out
    rc, out = run(["establish", "--name", "command post", "--2ic", "claude:bbbbbbbb"], capsys)
    assert rc == 0 and "ZERO HAS BEEN ESTABLISHED" in out.out and f"2IC = {TWO}" in out.out
    rc, out = run(["sitrep"], capsys)
    assert "ROLL CALL R-" in out.out
    rc, out = run(["comms"], capsys)
    assert out.out.startswith("COMMS CHECK")
    rc, out = run(["log", "--verify"], capsys)
    assert rc == 0 and "INTACT" in out.out
    rc, out = run(["--json"], capsys)
    assert json.loads(out.out)["established"] is True


def test_cli_refusals_exit_4(monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "aaaaaaaa-1")
    run(["open"], capsys)
    rc, out = run(["open", "--as", "claude:bbbbbbbb"], capsys)
    assert rc == net.REFUSED and "split-brain" in out.err
    rc, out = run(["checkin", "--as", "gemini:g1", "--job", "x"], capsys)
    assert rc == net.REFUSED and "sitrep incomplete" in out.err
    rc, out = run(["rollcall", "--as", "gemini:g1"], capsys)
    assert rc == net.REFUSED and "not Zero" in out.err


def test_cli_checkin_send_ack_close(monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "aaaaaaaa-1")
    run(["open"], capsys)
    rc, out = run(["checkin", "--as", "gemini:g1", "--job", "j", "--state", "idle", "--branch", "-", "--waiting", "-",
                   "--not-verified", "-", "--shared", "-"], capsys)
    assert rc == 0 and "CHECKED IN: gemini:g1@HOSTA" in out.out and "sitrep recorded" in out.out
    rc, out = run(["send", "radio", "check"], capsys)
    mid = out.out.split()[1].rstrip(",")
    rc, out = run(["ack", mid, "--as", "gemini:g1"], capsys)
    assert rc == 0 and f"ACKED {mid}" in out.out
    rc, out = run(["close"], capsys)
    assert rc == 0 and "NET CLOSED" in out.out


def test_fieldkit_net_routes_zero_verbs_and_keeps_the_network_tool(monkeypatch, capsys):
    from fieldkit import cli
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "aaaaaaaa-1")
    assert cli.main(["zero"]) == net.NONET
    assert cli.main(["net"]) == net.NONET
    assert cli.main(["net", "comms"]) == net.NONET
    assert "rollcall" in cli.ZERO_VERBS and "route" not in cli.ZERO_VERBS


def test_doctor_reports_each_item(tmp_path):
    class R:
        returncode, stdout, stderr = 1, "", ""
    rows = {i: o for i, o, _ in net.doctor(settings=tmp_path / "s.json", gemini=tmp_path / "g.md",
                                          agents=tmp_path / "a.md", run=lambda *a, **k: R())}
    assert rows["net log"] is True and rows["GEMINI.md rule"] is False and rows["scheduled comms check"] is False
    (tmp_path / "g.md").write_text("run fieldkit zero checkin at start", encoding="utf-8")
    rows = {i: o for i, o, _ in net.doctor(settings=tmp_path / "s.json", gemini=tmp_path / "g.md",
                                          agents=tmp_path / "a.md", run=lambda *a, **k: R())}
    assert rows["GEMINI.md rule"] is True


def test_hook_decides_well_under_100_ms_on_a_busy_log():
    """Owner 2026-10-26: hooks are cheap. A quiet hook call on a net with 2000 log lines and 30 stations: no
    subprocess, no network, under 100 ms (measured, median of 20)."""
    opened()
    for i in range(30):
        net.checkin(f"gemini:s{i}@{HOST}", now=T0 + i, env={}, ingest=False)
    for i in range(2000):
        net.ack(GEM, f"M-{i}", now=T0 + 100 + i)
    net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0 + 3000)
    times = []
    for i in range(20):
        t = time.perf_counter()
        net.hook_line(hook_call("bbbbbbbb-1", "PostToolUse"), "PostToolUse", now=T0 + 3001 + i)
        times.append(time.perf_counter() - t)
    assert sorted(times)[10] < 0.1, f"median {sorted(times)[10] * 1000:.1f} ms"


def test_guard_a_missing_station_reaches_only_the_tmp_inbox(tmp_path):
    """The real check() path, no inbox_add injected: the item lands in the test's tmp inbox, never the owner's."""
    from pathlib import Path
    from fieldkit.autopilot import inbox
    real = Path.home() / ".fieldkit" / "autopilot" / "inbox"
    before = sorted(p.name for p in real.glob("*.json")) if real.is_dir() else []
    opened()
    net.checkin(GEM, now=T0, env={"GEMINI_SESSION_ID": "known-session"})
    net.check(heal=False, now=T0 + 3601)
    assert str(inbox.INBOX).startswith(str(tmp_path))
    got = [inbox.ledger_file()] if inbox.ledger_file().is_file() else []   # the tmp agent ledger
    assert got and any(GEM in p.read_text(encoding="utf-8") for p in got)
    after = sorted(p.name for p in real.glob("*.json")) if real.is_dir() else []
    assert after == before


# ---------------------------------------------------------------- C2: a station on the other computer checks in

def test_hook_on_the_far_computer_learns_the_net_from_the_cable_and_checks_in_there(monkeypatch):
    """2026-10-28 on the VAIO: Zero's open and 8 handovers sat unread in the link inbox, no NET.yaml, so the hook
    said nothing and no VAIO station ever reached Zero. Now the hook ingests the cable and pushes its check-in."""
    monkeypatch.setattr(net, "ingest_cable", INGEST)
    monkeypatch.setattr(net, "machine", lambda: "VAIO")
    monkeypatch.setattr(net, "tag_of", lambda s: "[VAIO-LNX]" if s.endswith("@VAIO") else "")
    cab = FakeCable(["HOSTA"])
    monkeypatch.setattr(ch, "Cable", lambda *a, **k: cab)
    far_open = {"kind": "open", "id": "E-open", "from": ZERO, "epoch": 1,
                "data": {"net": {"net": "open", "epoch": 1, "interval_min": 15,
                                 "zero": {"station": ZERO, "machine": HOST}}}}
    monkeypatch.setattr(ch, "inbox_items", lambda since: [(3, far_open)] if since < 3 else [])
    call = {"session_id": "ffffffff-1", "cwd": "/x"}
    assert "Zero is " + ZERO in net._net_line(call, "UserPromptSubmit", now=T0)
    me = "claude:ffffffff@VAIO"
    assert [e["kind"] for e in cab.pushed] == ["checkin"] and cab.pushed[0]["from"] == me
    assert cab.pushed[0]["data"]["tag"] == "[VAIO-LNX]"
    net._net_line(call, "UserPromptSubmit", now=T0 + 120)             # within the interval: not sent again
    assert len(cab.pushed) == 1
    net._net_line(call, "UserPromptSubmit", now=T0 + 15 * 60 + 1)     # an interval later: the far lease renewed
    assert len(cab.pushed) == 2 and cab.pushed[1]["id"] != cab.pushed[0]["id"]


def test_a_hook_on_zeros_own_computer_sends_nothing_over_the_cable(monkeypatch):
    cab = FakeCable(["VAIO"])
    monkeypatch.setattr(ch, "Cable", lambda *a, **k: cab)
    opened()
    net._net_line({"session_id": "cccccccc-1"}, "UserPromptSubmit", now=T0)
    assert cab.pushed == []


def test_a_far_checkin_keeps_its_machine_tag_and_status_counts_each_machine(monkeypatch):
    monkeypatch.setattr(net, "ingest_cable", INGEST)
    opened()
    far = {"kind": "checkin", "id": "E-far2", "from": "claude:eeeeeeee@VAIO", "to": ZERO,
           "data": {"by": "hook", "tag": "[VAIO-LNX]"}, "epoch": 1}
    net.ingest_cable([(9, far)], now=T0)
    assert net.load_stations()["stations"]["claude:eeeeeeee@VAIO"]["tag"] == "[VAIO-LNX]"
    r = net.status(now=T0)
    row = next(x for x in r["rows"] if x["station"] == "claude:eeeeeeee@VAIO")
    assert row["tag"] == "[VAIO-LNX]"
    text = "\n".join(net.status_lines(r, now=T0))
    assert "[VAIO-LNX] claude:eeeeeeee@VAIO" in text and "[VAIO-LNX] 1 (1 UP)" in text


# ---------------------------------------------------------------- retire: Zero archives only into a new Zero
# owner 2026-10-30: "we can ALLOW 0 to archive itself AS LONG AS A NEW ZERO with a handover is created"

def _up(station, now):
    st = net.load_stations()
    net.renew(st, station, net.load_net(), now)
    net.save_stations(st)


def _arch(sid, target="self"):
    return {"tool_name": "mcp__ccd_session_mgmt__archive_session", "session_id": sid,
            "tool_input": {"session_id": target}}


def test_retire_refuses_zero_until_handover_new_zero_up_and_handoff_written(tmp_path):
    import os
    from fieldkit.zero import retire
    opened()
    v = retire.verdict(ZERO, now=T0 + 10)
    assert not v["ok"] and "hold the Zero seat" in v["reason"]
    assert retire.verdict(TWO, now=T0 + 10)["ok"]                       # never Zero: free to go
    net.on_rotate("aaaaaaaa-1", now=T0 + 20)                          # a pending rotation is not a handover
    assert "rotation is pending" in retire.verdict(ZERO, now=T0 + 30)["reason"]
    net.handover(ZERO, to=TWO, channels=[FakeChannel()], now=T0 + 40)
    v = retire.verdict(ZERO, now=T0 + 50)
    assert not v["ok"] and "not UP" in v["reason"]                     # the new Zero never checked in
    _up(TWO, T0 + 60)
    v = retire.verdict(ZERO, now=T0 + 70)
    assert not v["ok"] and "HANDOFF.md" in v["reason"]                 # no handover file yet
    f = tmp_path / "HANDOFF.md"
    f.write_text("old", encoding="utf-8")
    os.utime(f, (T0 - 3600, T0 - 3600))                               # written before the handover: stale
    assert "older than the handover" in retire.verdict(ZERO, now=T0 + 80)["reason"]
    os.utime(f, (T0 + 75, T0 + 75))
    assert retire.verdict(ZERO, now=T0 + 80)["ok"]


def test_retire_guard_on_archive_session(tmp_path):
    from fieldkit.autopilot import toolrouter
    from fieldkit.zero import retire
    opened()
    z = dict(net.load_net())
    z["zero"] = dict(z["zero"], host_session="local_zz")
    net.save_net(z)
    deny = toolrouter.verdict(_arch("aaaaaaaa-1"))
    assert deny and "ZERO RETIRE" in deny["hookSpecificOutput"]["permissionDecisionReason"]
    assert retire.pretool(_arch("bbbbbbbb-2", "local_zz"))               # another session archiving Zero's session
    assert retire.pretool(_arch("bbbbbbbb-2")) is None                   # a worker archiving itself
    assert retire.pretool(_arch("aaaaaaaa-1", "local_other")) is None    # Zero archiving some other session
    assert retire.pretool({"tool_name": "Bash", "session_id": "aaaaaaaa-1", "tool_input": {"command": "ls"}}) is None


def test_retire_cli_exit_codes(monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "aaaaaaaa-1")
    opened()
    assert net.main(["retire"]) == net.REFUSED and "RETIRE NOT YET" in capsys.readouterr().out
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "bbbbbbbb-2")
    assert net.main(["retire"]) == net.OK


# ---------------------------------------------------------------- owner 2026-11-03: no Zero UP -> a present session takes over

def _live(sid, now):
    st = net.load_stations()
    net.renew(st, sid, net.load_net(), now)
    net.save_stations(st)


def test_the_hook_of_the_2ic_assumes_when_zero_is_proven_dead():
    opened(second=TWO)
    late = T0 + 3 * 3600
    _live(ZERO, T0)
    die(ZERO)
    out = net._net_line({"session_id": "bbbbbbbb-1"}, "UserPromptSubmit", now=late)
    assert "assumed Zero" in out and net.zero_of(net.load_net()) == TWO and net.load_net()["epoch"] == 2


def test_a_headless_job_never_assumes_zero(monkeypatch, tmp_path):
    opened(second=TWO)
    late = T0 + 3 * 3600
    _live(ZERO, T0)
    die(ZERO)
    monkeypatch.setenv("FIELDKIT_JOB_DIR", str(tmp_path / "T-20261110-062546-40f9be"))
    out = net._net_line({"session_id": "bbbbbbbb-1"}, "UserPromptSubmit", now=late)
    assert "assumed" not in out and net.zero_of(net.load_net()) == ZERO and net.load_net()["epoch"] == 1


def test_the_hook_never_assumes_while_zero_is_up_or_silent():
    opened()
    _live(ZERO, T0)
    for dt in (60, 31 * 60):                                         # UP, then SILENT (one lapsed lease)
        out = net._net_line({"session_id": "bbbbbbbb-1"}, "UserPromptSubmit", now=T0 + dt)
        assert "assumed" not in out and net.zero_of(net.load_net()) == ZERO


def test_only_one_session_wins_the_assume():
    opened(second=TWO)
    die(ZERO)
    late = T0 + 3 * 3600
    _live(TWO, late - 5)
    _live(GEM, late - 5)
    net.handover(TWO, assume=True, channels=[FakeChannel()], now=late)
    with pytest.raises(net.Refused):                                  # the second finds Zero UP: refused, no epoch change
        net.handover(GEM, assume=True, channels=[FakeChannel()], now=late + 1)
    assert net.zero_of(net.load_net()) == TWO and net.load_net()["epoch"] == 2


def test_the_epoch_moving_inside_the_lock_refuses_the_handover(monkeypatch):
    opened(second=TWO)
    die(ZERO)
    late = T0 + 3 * 3600
    _live(TWO, late - 5)
    real = net.load_net
    calls = {"n": 0}

    def moved():                                                      # the net is at epoch 2 when the lock is taken
        calls["n"] += 1
        n = real()
        return dict(n, epoch=2) if calls["n"] >= 2 else n
    monkeypatch.setattr(net, "load_net", moved)
    with pytest.raises(net.Refused, match="another station won"):
        net.handover(TWO, assume=True, channels=[FakeChannel()], now=late)



def test_a_station_on_another_computer_never_assumes_from_a_zero_that_answers_the_cable(monkeypatch):
    # 2026-11-10: the ThinkPad's ZeroKeeper took Zero from a live VAIO Zero (epoch 36 -> 42, two Zeros)
    far = "claude:cccccccc@HOSTB"
    opened(second=far)                                              # Zero on HOSTA
    die(ZERO)
    late = T0 + 3 * 3600
    st = net.load_stations()
    net.renew(st, far, net.load_net(), late - 10)
    net.save_stations(st)
    with pytest.raises(net.Refused, match="answers over the cable"):
        net.handover(far, assume=True, channels=[FakeChannel()], now=late, far_alive=lambda: True)
    assert net.zero_of(net.load_net()) == ZERO
    monkeypatch.setattr(net, "machine", lambda: "HOSTB")             # asked on the other computer
    with pytest.raises(net.Refused, match="is IDLE, not MISSING"):   # a far process cannot be read: no proof
        net.handover(far, assume=True, channels=[FakeChannel()], now=late, far_alive=lambda: False)
    assert net.zero_of(net.load_net()) == ZERO


# ---------------------------------------------------------------- P24: four-part sitrep, unanswered stations

def test_p24_sitrep_in_four_parts_and_a_sitrep_missing_one_is_incomplete():
    opened()
    net.checkin(GEM, now=T0, env={})
    net.checkin(TWO, now=T0, env={})
    r = net.rollcall(ZERO, channels=[FakeChannel()], now=T0 + 10)
    net.checkin(GEM, sitrep=SIT4, now=T0 + 20, env={})
    net.checkin(TWO, sitrep=dict(SIT4, now="", left=""), now=T0 + 21, env={})
    rr = net.roll(net.load_net(), T0 + 30)
    got = {x["station"]: x for x in rr["rows"]}
    assert got[GEM]["status"] == "ANSWERED" and got[GEM]["sitrep"]["left"] == "open the PR"
    assert got[TWO]["status"] == "INCOMPLETE" and got[TWO]["missing_parts"] == ["doing now", "left to do"]
    text = "\n".join(net.roll_lines(rr))
    for label in ("started from:", "done so far:", "doing now:", "left to do:"):
        assert label in text
    assert "INCOMPLETE: no doing now, no left to do" in text and net.roll_level(rr["rows"]) == net.WARN
    assert r["entry"]["kind"] == "rollcall"
    with pytest.raises(ValueError, match="done so far"):
        net.check_sitrep(dict(SIT4, done="x" * (net.SITREP_MAX + 1)))
    args = ["checkin", "--as", "gemini:g9", "--job", "j", "--state", "working", "--branch", "b", "--waiting", "-",
            "--not-verified", "-", "--shared", "-", "--started", "s", "--done-so-far", "d", "--now", "n", "--left", "l"]
    assert net.main(args) == net.OK
    assert net.load_stations()["stations"]["gemini:g9@" + HOST]["sitrep"]["done"] == "d"


def test_p24_unanswered_stations_are_listed_with_session_host_and_one_exact_line(monkeypatch):
    opened()
    net.checkin(GEM, now=T0, env={})
    net.checkin(TWO, now=T0 - 3 * 3600, env={"CLAUDE_CODE_SESSION_ID": "bbbbbbbb-2222",
                                             "CLAUDE_CODE_HOST_SESSION_ID": "local_ABC123"})
    w = f"claude:cccccccc@{HOST}"
    net.checkin(w, now=T0 - 3 * 3600, env={"CLAUDE_CODE_SESSION_ID": "cccccccc-3333"})
    net.rollcall(ZERO, answer=1, channels=[FakeChannel()], now=T0 + 10)
    rr = net.roll(net.load_net(), T0 + 10 + 61)
    un = {x["station"]: x for x in rr["unanswered"]}
    assert set(un) == {GEM, TWO, w}
    assert un[TWO]["session"] == "bbbbbbbb-2222" and un[TWO]["host_session"] == "local_ABC123"
    assert un[TWO]["act"] == "send_message local_ABC123"
    assert un[w]["act"].startswith(f"fieldkit zero send --to {w}") and un[w]["host_session"] == ""
    assert any(x.startswith(f"  UNANSWERED {TWO}") and "desktop host local_ABC123" in x for x in net.roll_lines(rr))
    chk = net.check(now=T0 + 10 + 61, board=False, cable=FakeCable(), command_kw={"git": lambda a, c: None})
    assert {x["station"]: x["act"] for x in chk["unanswered"]}[TWO] == "send_message local_ABC123"
    # the hook's lease stores the host session too, when its environment has it
    monkeypatch.setenv("CLAUDE_CODE_HOST_SESSION_ID", "local_HOOK1")
    net.hook_line({"session_id": "dddddddd-4", "cwd": "/x"}, "UserPromptSubmit", now=T0 + 300)
    assert net.load_stations()["stations"][f"claude:dddddddd@{HOST}"]["host_session"] == "local_HOOK1"


def test_a_station_whose_ear_is_not_running_is_a_finding_of_the_comms_check(monkeypatch):
    """I-27 (owner, 2026-11-10): a listener died with its session and nothing said so; 97 notes sat unheard. The hook
    carries each station's ear to the net; the comms check lists it and a deaf station that is up is a WARN."""
    ear = {"v": {"state": "deaf", "unheard": 4}}
    monkeypatch.setattr(net, "_ear_of", lambda st: ear["v"])
    monkeypatch.setattr(net, "ear_at_checkin", lambda me, **k: {"state": "started"})  # no real listener process
    opened()
    net.hook_line(hook_call("aaaaaaaa-1"), "UserPromptSubmit", now=T0 + 1)
    net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0 + 1)
    r = net.check(heal=False, now=T0 + 2, board=False)
    assert r["deaf"] and TWO in r["deaf"] and r["level"] == net.WARN
    assert {x["station"]: x["ear"] for x in r["rows"]}[TWO] == "NOT RUNNING (4 unheard)"
    ear["v"] = {"state": "running", "unheard": 0}
    net.hook_line(hook_call("aaaaaaaa-1"), "UserPromptSubmit", now=T0 + 200)
    net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=T0 + 200)
    r = net.check(heal=False, now=T0 + 201, board=False)
    assert r["deaf"] == [] and r["level"] == net.OK
    assert {x["station"]: x["ear"] for x in r["rows"]}[TWO] == "running"


def test_roll_call_lists_every_deaf_station_in_one_line():
    """G14.27: the roll call names all deaf stations together."""
    rows = [{"station": "claude:a@X", "ear": "NOT RUNNING (2 unheard)", "state": "UP", "status": "ANSWERED"},
            {"station": "claude:b@X", "ear": "NOT RUNNING (0 unheard)", "state": "SILENT", "status": "LATE"},
            {"station": "claude:c@X", "ear": "running", "state": "UP", "status": "ANSWERED"}]
    lines = net.roll_lines({"rollcall": {"id": "R1", "at": "t", "deadline": 0}, "rows": rows, "unanswered": []})
    assert any(l.strip() == "DEAF STATIONS (2): claude:a@X, claude:b@X" for l in lines)


def test_a_deaf_ear_is_started_again_by_the_live_sessions_hook(monkeypatch):
    """G14.27: the 12 h ear ended; the next hook call of a live session starts it again, at most every EAR_RESTART_S."""
    started = []
    opened()
    monkeypatch.setattr(net, "_ear_of", lambda st: {"state": "deaf", "unheard": 0})
    monkeypatch.setattr(net, "ear_at_checkin", lambda me, **k: started.append(me) or {"state": "started"})
    net.hook_line(hook_call("aaaaaaaa-1"), "UserPromptSubmit", now=T0 + 100)
    net.hook_line(hook_call("aaaaaaaa-1"), "UserPromptSubmit", now=T0 + 110)
    assert len(started) == 1


def test_a_far_message_for_an_opencode_session_here_is_pushed_to_it_on_ingest(monkeypatch):
    """I-27: an OpenCode session hears a cable note within seconds (the link server ingests on arrival), through
    fieldkit peers, with the line that answers it over the cable; a note for a Claude station is not pushed there."""
    monkeypatch.setattr(net, "ingest_cable", INGEST)
    sent = []
    monkeypatch.setattr(ch.OpenCode, "push", lambda self, e, n: sent.append((self._sessions() if self._sessions
                                                                              else "all", e["text"])) or [])
    opened()
    far = {"kind": "msg", "id": "M-far-1", "from": "claude:zzzz@VAIO", "to": f"opencode:gorilla@{HOST}",
           "text": "hello", "ts": T0, "from_host": "VAIO"}
    assert net.ingest_cable([(9, far)], now=T0) == 1
    assert sent == [([{"name": "gorilla"}], 'hello (answer: fieldkit zero send --as opencode:NAME --to '
                                             'claude:zzzz@VAIO "TEXT")')]
    claude = dict(far, id="M-far-2", to=TWO)
    net.ingest_cable([(10, claude)], now=T0)
    assert len(sent) == 1


def test_an_ended_hook_session_is_folded_not_listed_as_missing():
    opened()
    late = T0 + 3 * 3600
    st = net.load_stations()
    net.renew(st, "claude:cccccccc@" + HOST, net.load_net(), T0, via="hook")     # a session that ended hours ago
    net.renew(st, ZERO, net.load_net(), late)
    net.save_stations(st)
    r = net.status(now=late)
    assert [x["state"] for x in r["rows"] if x["station"].startswith("claude:cccccccc")] == ["ENDED"]
    text = "\n".join(net.status_lines(r, now=late))
    assert "1 ENDED" in text and "cccccccc" not in text and "0 MISSING" in text
    out = net._net_line({"session_id": "aaaaaaaa"}, "UserPromptSubmit", now=late)
    assert "cccccccc" not in out


def test_net_message_stamps_sent_time_and_wakes_only_claude_recipients(monkeypatch):
    import re

    opened()
    wakes = []
    monkeypatch.setattr(
        net,
        "wake_claude_session",
        lambda e, n, st=None, now=None: wakes.append((e["to"], e["id"])) or {"ok": True, "wake": f"WAKE {e['to']} {e['id']}"},
    )

    # (1) delivered text contains 'sent HH:MM' and 'min ago'
    sent_ts = T0
    delivered_ts = T0 + 31 * 60
    net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=sent_ts - 1)
    r_claude = net.send(ZERO, "hello claude", to=TWO, channels=[FakeChannel()], now=sent_ts)
    assert r_claude["entry"].get("sent_at")
    line = ch.human(r_claude["entry"], net.load_net(), now=delivered_ts)
    assert re.search(r"NET MESSAGE M-[0-9a-f]+ sent \d{2}:\d{2} \(31 min ago\) from ", line), line
    hook_out = net.hook_line(hook_call("bbbbbbbb-1"), "UserPromptSubmit", now=delivered_ts)
    assert "31 min ago)" in hook_out and re.search(r"sent \d{2}:\d{2} \(31 min ago\)", hook_out)

    # (2) send to claude:... calls wake once
    assert len(wakes) == 1 and wakes[0][0] == TWO

    # (3) send to antigravity:... does NOT call wake
    net.send(ZERO, "hello agy", to=f"antigravity:worker1@{HOST}", channels=[FakeChannel()], now=sent_ts + 1)
    assert len(wakes) == 1


def test_a_station_with_no_session_and_no_process_is_shown_gone_once_then_dropped(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path))
    ghost = f"gemini:waves123@{HOST}"
    net.open_net(ZERO, channels=[FakeChannel()], now=T0, env={})
    net.checkin(ghost, now=T0 + 1, env={})
    later = T0 + 10 * 3600
    first = net.check(now=later, board=False, channels=[FakeChannel()])
    assert any("GONE" in e and ghost in e for e in first["events"])
    assert not any(x["station"] == ghost for x in first["unanswered"])
    second = net.check(now=later + 60, board=False, channels=[FakeChannel()])
    assert not any(x["station"] == ghost for x in second["rows"])
    assert not any(x["station"] == ghost for x in net.roll(net.load_net(), later + 60)["rows"])


def test_findings_exit_3_not_the_bad_usage_code():
    assert net.ALARM == 3 and net.ALARM != 2 and net.NONET != net.ALARM


def test_retire_reads_the_last_handover_from_net_yaml_not_the_log(monkeypatch):
    """G19.33: after a handover the archive check reads NET.yaml; an old net with no record falls back to the log."""
    from fieldkit.zero import retire
    opened()
    net.handover(ZERO, to=TWO, channels=[FakeChannel()], now=T0 + 40)
    assert net.load_net()["last_handover"][ZERO]["ts"] == T0 + 40
    with monkeypatch.context() as m:                                    # undo() would also undo the net's own test folder
        m.setattr(net, "iter_entries", lambda *a, **k: (_ for _ in ()).throw(AssertionError("log was read")))
        assert retire._last_handover_from(ZERO)["ts"] == T0 + 40
        assert retire._last_handover_from(TWO) is None
    old = dict(net.load_net())
    old.pop("last_handover")                                            # a net written before this record existed
    assert retire._last_handover_from(ZERO, old)["ts"] == T0 + 40


def test_a_note_to_a_former_zero_is_forwarded_without_reading_the_log(monkeypatch):
    """G19.32 B005-05: the former Zeros live in NET.yaml; an old net with no list falls back to the log."""
    opened()
    net.handover(ZERO, to=TWO, channels=[FakeChannel()], now=T0 + 40)
    n = net.load_net()
    assert n["former_zeros"] == [ZERO]
    with monkeypatch.context() as m:
        m.setattr(net, "entries", lambda *a, **k: (_ for _ in ()).throw(AssertionError("log was read")))
        assert net.resolve_to("claude:cccccccc@HOSTA", ZERO, n, T0 + 50)[:2] == (TWO, ZERO)
    old = dict(n)
    old.pop("former_zeros")
    net.save_net(old)                                                   # Zero is permanent: no seat change will fill it
    assert ZERO in net.former_zeros(old)
    assert ZERO in net.load_net()["former_zeros"]
    listed = {"former_zeros": ["claude:dddddddd@HOSTA"]}                # a list that exists grows by the Zero that left
    net._record_former(listed, ZERO)
    assert listed["former_zeros"] == sorted(["claude:dddddddd@HOSTA", ZERO])


@pytest.mark.parametrize("ended,told", [(False, [1, 2, 4, 8, 16, 32, 64]), (True, [1, 2])])
def test_a_station_that_stays_silent_is_written_when_its_count_doubles_not_every_time(ended, told):
    """2026-12-24: stations silent since November were written every half hour, 12,000 lines (5 MB) a day."""
    logged, written = 0, []
    for m in range(1, 101):
        if net.miss_due(logged, m, ended):
            logged = m
            written.append(m)
    assert written == told
    assert net.miss_due(0, 9, ended)                  # first seen late: still written


# 2026-12-24 03:24: the net's lock was held for more than 5 s, the keeper gave up like a hook does, and six findings that
# needed Zero were said to nobody.
def test_a_held_net_lock_is_waited_for_as_long_as_the_caller_allows(tmp_path, monkeypatch):
    import threading

    from fieldkit.core.oslock import FileLock
    net.coord().mkdir(parents=True, exist_ok=True)
    other = FileLock(net.coord() / "net.lock")
    assert other.take()
    monkeypatch.setattr(net, "LOCK_WAIT_S", 0.1)
    with pytest.raises(OSError):
        with net._Lock():
            pass
    monkeypatch.setattr(net, "LOCK_WAIT_S", 30)
    threading.Timer(0.3, other.release).start()
    with net._Lock():
        assert other.f is None                       # it waited for the holder, it did not take the lock from it


def test_the_keeper_waits_longer_than_a_hook(monkeypatch):
    from fieldkit.lifecycle import keeper, prwake
    monkeypatch.setattr(net, "LOCK_WAIT_S", 5)
    seen = []
    monkeypatch.setattr(prwake.Ports, "zero", lambda self: "claude:z@m")
    monkeypatch.setattr(prwake.Ports, "send", lambda self, to, text: seen.append((to, text, net.LOCK_WAIT_S)))
    keeper.Ports.wake_zero(object(), "WAKE")
    assert seen == [("claude:z@m", "WAKE", keeper.NET_LOCK_WAIT_S)] and keeper.NET_LOCK_WAIT_S >= 60


def test_a_seat_change_nobody_adopted_is_a_note_for_agents_never_an_owner_item(monkeypatch):
    from fieldkit.autopilot import inbox
    from fieldkit.zero import failover, pace
    opened()
    monkeypatch.setattr(failover, "unexecuted", lambda now: {"id": "M-9", "kind": "handover", "text": "Zero moved"})
    monkeypatch.setattr(pace, "push", lambda *a, **k: ("P", ""))
    filed = []
    monkeypatch.setattr(inbox, "add", lambda title, why, command="", kind="", **k: filed.append((title, kind)))
    net.check(heal=False, channels=[FakeChannel()], now=T0 + 60, board=False)
    assert ("net: the other computer has not adopted the new Zero", "net") in filed


def test_a_program_that_can_wait_waits_as_long_as_it_says(monkeypatch, tmp_path):
    """The keeper sets 60 s; a hook keeps 5. The lock is held here the whole time, and the clock is a fake one."""
    clock_now, tries = [0.0], []
    monkeypatch.setattr(net, "coord", lambda: tmp_path)

    class Time:
        time = staticmethod(lambda: clock_now[0])

        @staticmethod
        def sleep(s):
            tries.append(s)
            clock_now[0] += 1
    with net._Lock():
        monkeypatch.setattr(net, "time", Time)
        for wait in (5, 60):
            monkeypatch.setattr(net, "LOCK_WAIT_S", wait)
            tries.clear()
            with pytest.raises(OSError):
                net._Lock().__enter__()
            assert wait <= len(tries) <= wait + 2
        monkeypatch.undo()


def test_g19_275_a_gone_station_is_set_off_on_proof_and_a_new_note_wakes_at_once():
    """First stage (W88): the comms check renews the ear of a live session whose ear ended; no proof of life, no start."""
    started = []
    ended = lambda s: {"state": "stopped"}  # noqa: E731
    go = lambda s: started.append(s) or {"pid": 7}  # noqa: E731
    assert net.renew_ear("claude:a@" + net.machine(), (0, False, "OK"), ended, go) == ["claude:a@" + net.machine() + " ear renewed (pid 7)"]
    assert net.renew_ear("claude:a@" + net.machine(), (2, False, "OK"), ended, go) == []            # silent is not live
    assert net.renew_ear("claude:a@" + net.machine(), (0, False, "OK"), lambda s: {"state": "running"}, go) == []
    assert net.renew_ear("claude:a@" + net.machine(), (0, False, "OK"), lambda s: {"state": "never"}, go) == []
    assert len(started) == 1


def test_g19_274_a_send_over_the_cap_is_queued_and_delivered_in_order(monkeypatch):
    opened()
    monkeypatch.setattr(ch, "default", lambda: [FakeChannel()])
    cap = net.DEFAULTS["per_minute"]
    for i in range(cap):
        net.send(ZERO, f"m{i}", channels=[FakeChannel()], now=T0 + i)
    places = [net.send(ZERO, f"q{i}", channels=[FakeChannel()], now=T0 + 10 + i).get("queued") for i in range(4)]
    assert places == [1, 2, 3, 4]                        # the case is there: four notes wait, none refused
    assert len(net._outbox_rows()) == 4
    assert net.drain_outbox(ZERO, now=T0 + 200) == 4     # a free minute: all four go, oldest first
    texts = [e["text"] for _, e in net.entries(0) if e.get("kind") == "msg"]
    assert texts[cap:] == ["q0", "q1", "q2", "q3"]
    assert net._outbox_rows() == []


def test_g19_275_a_missing_station_with_a_gone_process_is_set_off_not_filed(monkeypatch):
    opened()
    net.checkin(GEM, now=T0, env={"GEMINI_SESSION_ID": "known-session"})
    box = []
    add = lambda *a: box.append(a)                                   # noqa: E731
    monkeypatch.setattr(net.alive, "proof", lambda *a: (None, "no proof"))
    net.check(heal=False, now=T0 + 3601, inbox_add=add, board=False)
    assert len([b for b in box if GEM in b[0]]) == 1                 # the case is there: silent, no proof, one line
    net.checkin(GEM, now=T0 + 4000, env={"GEMINI_SESSION_ID": "known-session"})
    box.clear()
    monkeypatch.setattr(net.alive, "proof", lambda *a: (True, "its process 9 is gone"))
    r = net.check(heal=False, now=T0 + 4000 + 3601, inbox_add=add, board=False)
    assert not [b for b in box if GEM in b[0]]
    assert any(f"{GEM} set OFF" in e for e in r["events"])
    assert net.load_stations()["stations"][GEM]["off"] is True


def test_g19_275_a_note_new_to_the_session_wakes_at_once_a_repeat_stays_held():
    from fieldkit.peers import ear_wake as ew
    rate = {}
    assert ew.allow("s", 1000.0, rate=rate, ids=["A"])
    assert not ew.allow("s", 1010.0, rate=rate, ids=["A"])           # the same note: held and counted
    assert ew.allow("s", 1020.0, rate=rate, ids=["B"])               # a new note: at once
    assert rate["s"]["suppressed"] == 1 and rate["s"]["sent"] == 2
    for i in range(ew.EARLY_WAKES):
        ew.allow("s", 1030.0, rate=rate, ids=[f"N{i}"])
    assert not ew.allow("s", 1031.0, rate=rate, ids=["Z"])           # a burst of new notes is still capped
    assert ew.allow("s", 1000.0 + ew.WAKE_WINDOW_S, rate=rate, ids=["Z"])
