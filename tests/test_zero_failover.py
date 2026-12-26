"""Zero failover from any machine (owner order 2026-12-10): depose, revoke, the succession order, the quorum-gated
watchdog, health, the post-mortem and the drill. Every refusal that keeps split-brain out is proven to still fire
while Zero is live and in lease. Fake channels, no cable, a fixed clock, a tmp coordination folder."""
import json

import pytest


from fieldkit.zero import channels as ch
from fieldkit.zero import failover as fo
from fieldkit.zero import net

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

T0 = 1_800_000_000.0
HOST, FAR = "HOSTA", "HOSTB"
ZERO = f"claude:aaaaaaaa@{HOST}"
TWO = f"claude:bbbbbbbb@{HOST}"
THREE = f"claude:cccccccc@{HOST}"
FARZ = f"claude:ffffffff@{FAR}"
INGEST = net.ingest_cable                              # the real one, before the fixture fakes it
LATE = T0 + 2 * 3600                                   # every lease opened at T0 has lapsed by far more than the grace


class NoCable:
    def devices(self):
        return []

    def hello(self, d):
        return {"ok": False}

    def push(self, entry, n):
        return []


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path))
    monkeypatch.setattr(net, "machine", lambda: HOST)
    monkeypatch.setattr(net, "_key", lambda: None)
    monkeypatch.setattr(net, "ingest_cable", lambda *a, **k: 0)
    monkeypatch.setattr(ch, "default", lambda: [])
    monkeypatch.setattr(ch, "Cable", lambda *a, **k: NoCable())
    from fieldkit.autopilot import inbox, room
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "autopilot"))
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "autopilot" / "inbox")
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    return tmp_path


def opened(zero=ZERO, second=None):
    net.open_net(zero, second=second, channels=[], now=T0, env={})


def up(station, t):
    net.checkin(station, now=t, env={}, ingest=False, cable=NoCable())


# ---------------------------------------------------------------- the refusals still fire while Zero is in lease

def test_agent_never_deposes_a_zero_in_lease():
    opened()
    up(TWO, T0 + 60)
    with pytest.raises(net.Refused, match="only the owner deposes a live Zero"):
        fo.depose(TWO, "owner said move it", owner=False, now=T0 + 120, channels=[])
    assert net.zero_of(net.load_net()) == ZERO


def test_watchdog_never_moves_a_zero_in_lease():
    opened(second=TWO)
    up(TWO, T0 + 60)
    r = fo.tick(T0 + 120, channels=[])
    assert r["action"] == "none" and net.zero_of(net.load_net()) == ZERO


def test_open_and_assume_refusals_unchanged():
    opened(second=TWO)
    up(TWO, T0 + 60)
    with pytest.raises(net.Refused, match="split-brain refused"):
        net.open_net(TWO, channels=[], now=T0 + 60, env={})
    with pytest.raises(net.Refused, match="not MISSING"):
        net.handover(TWO, assume=True, channels=[], now=T0 + 60, env={})


def test_depose_needs_the_owners_words():
    opened()
    with pytest.raises(net.Refused, match="owner's words"):
        fo.depose(TWO, "  ", owner=True, now=T0 + 60, channels=[])


def test_owner_present_needs_a_tty_and_no_agent():
    class T:
        def __init__(self, v):
            self.v = v

        def isatty(self):
            return self.v
    assert fo.owner_present({}, T(True), T(True))
    assert not fo.owner_present({"CLAUDE_CODE_SESSION_ID": "x"}, T(True), T(True))
    assert not fo.owner_present({}, T(False), T(True))


# ---------------------------------------------------------------- depose

def test_owner_deposes_a_live_zero_with_epoch_and_postmortem(_iso):
    opened()
    ep = net.load_net()["epoch"]
    r = fo.depose(TWO, "owner order 2026-12-10: move Zero", owner=True, now=T0 + 60, channels=[])
    n = net.load_net()
    assert net.zero_of(n) == TWO and n["epoch"] == ep + 1 and r["previous"] == ZERO
    assert r["entry"]["kind"] == "depose" and "owner order" in r["entry"]["text"]
    assert (_iso / "postmortems").is_dir() and r["postmortem"].endswith(f"-depose-e{ep + 1}.md")
    with pytest.raises(net.Refused, match="not Zero|stale epoch"):
        net.require_zero(n, ZERO, ep)                 # the old Zero is fenced


def test_agent_deposes_a_lapsed_far_zero_with_words():
    opened(zero=FARZ)                                 # the far Zero's lease, as seen here, lapsed
    up(TWO, LATE)
    r = fo.depose(TWO, "owner order: Zero to the ThinkPad", owner=False, now=LATE + 60, channels=[])
    assert net.zero_of(r["net"]) == TWO and r["entry"]["data"]["in_lease"] is False


def test_a_far_zero_heard_lately_counts_as_in_lease():
    """2026-12-10: a VAIO Zero 6 minutes old had no lease here; its own handover line on the log proves it alive."""
    opened(zero=FARZ)
    up(TWO, LATE)
    net.append("handover", FARZ, text="Zero is now far", now=LATE - 300)
    with pytest.raises(net.Refused, match="only the owner deposes a live Zero"):
        fo.depose(TWO, "owner order: Zero to the ThinkPad", owner=False, now=LATE, channels=[])
    net.save_net(dict(net.load_net(), **{"2ic": {"station": TWO}}))
    assert fo.tick(LATE, witness=lambda n, t: True, channels=[])["action"] == "none"


def test_depose_to_a_named_station():
    opened()
    r = fo.depose(TWO, "owner order: Zero to three", to=THREE, owner=True, now=T0 + 60, channels=[])
    assert net.zero_of(r["net"]) == THREE


# ---------------------------------------------------------------- revoke

def test_revoke_fences_a_computer_and_readmit_is_owner_only():
    opened()
    fo.revoke(ZERO, FAR, "seen running unknown code", owner=False, now=T0 + 60, channels=[])
    assert fo.is_revoked(FARZ)
    with pytest.raises(net.Refused, match="revoked computer"):
        fo.depose(ZERO, "owner order: Zero far", to=FARZ, owner=True, now=T0 + 90, channels=[])
    with pytest.raises(net.Refused, match="revoked computer"):
        net.handover(ZERO, to=FARZ, channels=[], now=T0 + 90, env={})
    with pytest.raises(net.Refused, match="only the owner re-admits"):
        fo.readmit(ZERO, FAR, owner=False, now=T0 + 120, channels=[])
    fo.readmit(ZERO, FAR, owner=True, now=T0 + 120, channels=[])
    assert not fo.is_revoked(FARZ)


def test_only_zero_or_owner_revokes():
    opened()
    with pytest.raises(net.Refused, match="not Zero"):
        fo.revoke(TWO, FAR, "a station tries", owner=False, now=T0 + 60, channels=[])


def test_ingest_refuses_notes_from_a_revoked_computer():
    opened()
    fo.revoke(ZERO, FAR, "compromised", owner=False, now=T0 + 60, channels=[])
    claim = {"id": "E-far1", "kind": "handover", "from": FARZ, "from_host": FAR,
             "data": {"net": {"epoch": 99, "zero": {"station": FARZ}, "net": "open"}}}
    INGEST(items=[(1, claim)], now=T0 + 90)
    assert net.zero_of(net.load_net()) == ZERO and net.load_net()["epoch"] != 99



def test_ingest_adopts_a_higher_epoch_depose():
    opened()
    far = {"id": "E-far2", "kind": "depose", "from": FARZ, "from_host": FAR,
           "data": {"net": {"net": "open", "epoch": 50, "zero": {"station": FARZ, "machine": FAR}}}}
    INGEST(items=[(1, far)], now=T0 + 90)
    assert net.zero_of(net.load_net()) == FARZ   # the Zero here steps down to the higher epoch


# ---------------------------------------------------------------- succession and the watchdog

def test_succession_order_2ic_first_then_written():
    opened(second=TWO)
    fo.set_succession(ZERO, [THREE, TWO], now=T0 + 30)
    assert fo.succession() == [TWO, THREE]


def test_succession_refuses_a_revoked_computer():
    opened()
    fo.revoke(ZERO, FAR, "compromised", owner=False, now=T0 + 10, channels=[])
    with pytest.raises(net.Refused, match="revoked computer"):
        fo.set_succession(ZERO, [FARZ], now=T0 + 30)


def die(station):
    """Proof of death (I-60): the process recorded at its check-in is one no computer has."""
    st = net.load_stations()
    st["stations"][station].update(pid=2 ** 31 - 2, pid_start=1.0)
    net.save_stations(st)


def test_watchdog_never_moves_an_idle_zero_on_this_computer():
    opened(second=TWO)
    up(TWO, LATE)
    r = fo.tick(LATE + 60, witness=lambda n, t: True, channels=[])
    assert r["action"] == "none" and "IDLE" in r["why"] and net.zero_of(net.load_net()) == ZERO


def test_watchdog_fails_over_a_dead_zero_on_this_computer():
    opened(second=TWO)
    die(ZERO)
    up(TWO, LATE)
    r = fo.tick(LATE + 60, channels=[])
    assert r["action"] == "failover" and net.zero_of(net.load_net()) == TWO
    assert r["entry"]["kind"] == "failover" and r["postmortem"]


def test_the_checks_own_state_line_does_not_keep_a_dead_zero_alive():
    """2026-12-20: the comms check writes `state` in Zero's name; the watchdog read it as a sign of life."""
    opened(second=TWO)
    die(ZERO)
    up(TWO, LATE)
    net.append("state", ZERO, now=LATE + 50)
    assert fo.tick(LATE + 60, channels=[])["action"] == "failover"


def test_a_real_line_from_zero_still_keeps_the_seat():
    opened(second=TWO)
    die(ZERO)
    up(TWO, LATE)
    net.append("msg", ZERO, text="working", now=LATE + 50)
    assert fo.tick(LATE + 60, channels=[])["action"] == "none" and net.zero_of(net.load_net()) == ZERO


def test_watchdog_waits_for_the_grace():
    opened(second=TWO)
    die(ZERO)
    lease_end = net.load_stations()["stations"][ZERO]["lease_until"]
    up(TWO, lease_end + 60)
    r = fo.tick(lease_end + 60, channels=[])
    assert r["action"] == "page" and net.zero_of(net.load_net()) == ZERO


def test_watchdog_fails_closed_on_a_partition_without_witness():
    opened(zero=FARZ, second=TWO)
    up(TWO, LATE)
    r = fo.tick(LATE + 60, channels=[])
    assert r["action"] == "page" and net.zero_of(net.load_net()) == FARZ


def test_watchdog_with_a_witness_fails_over_a_far_zero():
    opened(zero=FARZ, second=TWO)
    up(TWO, LATE)
    r = fo.tick(LATE + 60, witness=lambda n, t: True, channels=[])
    assert r["action"] == "failover" and net.zero_of(net.load_net()) == TWO


def test_watchdog_acts_only_on_the_successors_computer():
    opened(second=f"claude:dddddddd@{FAR}")
    die(ZERO)
    net.renew(st := net.load_stations(), f"claude:dddddddd@{FAR}", net.load_net(), LATE)
    net.save_stations(st)
    r = fo.tick(LATE + 60, channels=[])
    assert r["action"] == "none" and "its watchdog acts" in r["why"]


def test_watchdog_refuses_a_lease_with_clock_skew():
    opened(second=TWO)
    die(ZERO)
    up(TWO, LATE)
    r = fo.tick(LATE + 60, skew_s=600, channels=[])
    assert r["action"] == "none" and net.zero_of(net.load_net()) == ZERO


def test_watchdog_pages_when_no_successor_is_up():
    opened(second=TWO)
    die(ZERO)
    r = fo.tick(LATE, channels=[])
    assert r["action"] == "page"


# ---------------------------------------------------------------- health, drill, CLI

def test_health_names_disk_and_clock():
    assert fo.health(skew_s=0, disk_free=10 << 30) == [("OK", "disk and clock fine")]
    names = [s for s, _ in fo.health(skew_s=300, disk_free=1 << 20)]
    assert names == ["DISK-LOW", "CLOCK-SKEW"]


def test_drill_passes_every_case():
    rows = fo.drill(now=T0)
    assert rows and all(ok for _, ok, _ in rows), rows


def test_cli_depose_refused_exit_4(capsys):
    opened()
    up(TWO, T0 + 60)
    rc = net.main(["depose", "--why", "owner said so today", "--as", "claude:bbbbbbbb"])
    assert rc == net.REFUSED and "only the owner" in capsys.readouterr().err


def test_a_page_becomes_one_inbox_item_per_lapsed_lease():
    st, filed = {"stations": {ZERO: {"lease_until": T0}}, "meta": {}}, []
    opened()
    n = net.load_net()
    for _ in range(2):
        net._page_owner(st, n, {"why": "no successor is UP"}, lambda *a: filed.append(a), [])
    assert len(filed) == 1 and ZERO in filed[0][0]
    st["stations"][ZERO]["lease_until"] = T0 + 60
    net._page_owner(st, n, {"why": "again"}, lambda *a: filed.append(a), [])
    assert len(filed) == 2


class PairedCable(NoCable):
    pushed = []

    def devices(self):
        return ["peer"]

    def push(self, entry, n):
        PairedCable.pushed.append(entry)
        return []


def test_a_seat_change_has_an_ack_deadline_and_the_listeners_ack_clears_it(monkeypatch):
    opened()
    monkeypatch.setattr(ch, "Cable", lambda *a, **k: PairedCable())
    e = net.append("handover", ZERO, data=fo.ack_deadline(net.load_net(), T0), now=T0)
    by = e["data"]["ack_by"]
    assert fo.unexecuted(by - 1) is None
    monkeypatch.setattr(net, "entries", lambda *a, **k: pytest.fail("the whole log was read"))
    assert fo.unexecuted(by + 1)["id"] == e["id"]
    net.append("handover", TWO, data={"relayed": True, "ack_by": by}, now=T0 + 1)      # another computer's own change
    net.append("ack", TWO, ref="E-another", data={"executed": True}, now=T0 + 1)
    assert fo.unexecuted(by + 1)["id"] == e["id"]
    index = net.coord() / "NET.ackindex.json"                      # an index written before it kept the seat change
    index.write_text(json.dumps({k: v for k, v in json.loads(index.read_text(encoding="utf-8")).items()
                                 if k not in ("move", "moved_to")}),
                     encoding="utf-8")
    assert fo.unexecuted(by + 1)["id"] == e["id"]
    fo.executed(e, by + 2)
    assert PairedCable.pushed[-1]["ref"] == e["id"]
    assert fo.unexecuted(by + 3) is None


def test_without_a_paired_computer_there_is_no_deadline():
    opened()
    assert fo.ack_deadline(net.load_net(), T0) == {}


def test_health_names_heat_a_lost_login_and_a_usage_limit(tmp_path):
    g = tmp_path / "goals" / "g1"
    g.mkdir(parents=True)
    (g / "state.json").write_text('{"paused_until": %d, "pause_why": "planner: usage_limit: x"}' % (T0 + 60))
    more = [lambda n: fo.thermal_state(n, temp=95.0), lambda n: fo.credentials_state(n, lambda: {"ok": False, "why": "out"}),
            lambda n: fo.quota_state(n, tmp_path / "goals")]
    assert [s for s, _ in fo.health(T0, disk_free=10 ** 12, more=more)] == ["THERMAL-HOT", "CREDENTIALS", "QUOTA"]
    assert fo.thermal_state(T0, temp=60.0) is None and fo.quota_state(T0 + 3600, tmp_path / "goals") is None


def test_tick_reads_the_net_log_for_last_heard_once(monkeypatch):
    """G19.31: lapsed and quorum shared one 4 MB log read each; a tick makes exactly one."""
    opened(zero=FARZ)
    calls = []
    real = fo.last_heard
    monkeypatch.setattr(fo, "last_heard", lambda z: calls.append(z) or real(z))
    fo.tick(now=LATE, witness=lambda n, t: True, channels=NoCable())
    assert len(calls) <= 1


def test_a_seat_change_loses_when_another_station_moved_the_epoch_meanwhile(monkeypatch):
    """The fence inside the lock: a second change made from the same epoch is refused and changes nothing."""
    opened()
    ep = net.load_net()["epoch"]
    real_seat, real_enter, armed = fo._seat, net._Lock.__enter__, []

    def seat(*a, **k):
        armed.append(1)
        return real_seat(*a, **k)

    def enter(self):
        r = real_enter(self)
        if armed:
            armed.clear()
            n = net.load_net()
            n["epoch"] = ep + 1                       # another station won while this one waited for the lock
            net.save_net(n)
        return r

    monkeypatch.setattr(fo, "_seat", seat)
    monkeypatch.setattr(net._Lock, "__enter__", enter)
    with pytest.raises(net.Refused, match="another station won"):
        fo.depose(TWO, "owner order 2026-12-10: move Zero", owner=True, now=T0 + 60, channels=[])
    assert net.zero_of(net.load_net()) == ZERO
