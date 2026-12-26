"""The Zero seat is never taken from a live idle Zero (owner, 2026-12-11, I-60). On that day a session's prompt hook
read a lapsed lease as death and moved the seat from an open, running Zero to a cold session. Here: idle is IDLE, the
seat moves only on proof of death and only to the named 2IC, and an idle Zero with old unread traffic is woken once.
A real process of this test stands for the live Zero; a tmp coordination folder, no cable, a fixed clock."""
import json
import os
import time

import pytest

from fieldkit.zero import alive
from fieldkit.zero import channels as ch
from fieldkit.zero import failover as fo
from fieldkit.zero import net

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

T0 = 1_800_000_000.0
HOST = "HOSTA"
ZERO, TWO, GEM = f"claude:aaaaaaaa@{HOST}", f"claude:bbbbbbbb@{HOST}", f"gemini:gem@{HOST}"
LATE = T0 + 3 * 1800 + 60                                  # three lease lengths past the lease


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
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.setattr(net, "machine", lambda: HOST)
    monkeypatch.setattr(net, "_key", lambda: None)
    monkeypatch.setattr(net, "ingest_cable", lambda *a, **k: 0)
    monkeypatch.setattr(alive, "host_process", lambda *a, **k: {})
    monkeypatch.setattr(alive, "archived", lambda *a, **k: False)
    monkeypatch.setattr(ch, "default", lambda: [])
    monkeypatch.setattr(ch, "Cable", lambda *a, **k: NoCable())
    from fieldkit.autopilot import inbox, room
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "autopilot"))
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "autopilot" / "inbox")
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    (tmp_path / "room").mkdir()
    return tmp_path


def record(**kw):
    st = net.load_stations()
    st["stations"][ZERO].update(kw)
    net.save_stations(st)


def opened(second=None, pid=None):
    """Zero opened at T0. pid "live": this test process; "dead": a number no computer has."""
    net.open_net(ZERO, second=second, channels=[], now=T0, env={})
    if pid == "live":
        me = os.getpid()
        record(pid=me, pid_start=alive.contain.ctime(me))
    elif pid == "dead":
        record(pid=2 ** 31 - 2, pid_start=1.0)


def prompt(session, now=LATE):
    return net._net_line({"session_id": session}, "UserPromptSubmit", now=now)


def seat():
    return net.zero_of(net.load_net()), net.load_net()["epoch"]


def ledger(tmp):
    p = tmp / "autopilot" / "agent-ledger.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []


# ---------------------------------------------------------------- idle is not dead

def test_an_idle_zero_whose_process_runs_is_not_assumed_by_another_prompt():
    opened(second=TWO, pid="live")
    assert net.zero_state(ZERO, net.load_stations()["stations"][ZERO], LATE) == "IDLE"
    assert "assumed" not in prompt("bbbbbbbb-1")                          # even the 2IC
    with pytest.raises(net.Refused, match="is IDLE, not MISSING"):
        net.handover(TWO, assume=True, channels=[], now=LATE, env={})
    assert fo.tick(LATE, channels=[])["action"] == "none"
    with pytest.raises(net.Refused, match="only the owner deposes a live Zero"):
        fo.depose(TWO, "owner said move it", owner=False, now=LATE, channels=[])
    assert seat() == (ZERO, 1)
    r = net.status(now=LATE)
    assert {x["station"]: x["state"] for x in r["rows"]}[ZERO] == "IDLE" and r["level"] != net.ALARM


def test_no_process_recorded_is_unknown_and_never_death():
    opened(second=TWO)
    assert "assumed" not in prompt("bbbbbbbb-1") and seat() == (ZERO, 1)


# ---------------------------------------------------------------- proven dead

def test_a_dead_pid_is_assumed_by_the_named_2ic_only(_iso):
    opened(second=TWO, pid="dead")
    st = net.load_stations()
    net.renew(st, TWO, net.load_net(), LATE - 5)
    net.save_stations(st)
    assert "assumed" not in prompt("cccccccc-1") and seat() == (ZERO, 1)  # another session, the 2IC is UP
    assert not ledger(_iso)
    assert "assumed Zero" in prompt("bbbbbbbb-1") and seat() == (TWO, 2)


def test_a_dead_pid_with_no_2ic_files_one_item_and_takes_nothing(_iso):
    opened(pid="dead")
    first = prompt("bbbbbbbb-1")
    prompt("bbbbbbbb-1", now=LATE + 120)
    prompt("cccccccc-1", now=LATE + 180)
    assert "no 2IC is named" in first and seat() == (ZERO, 1)
    rows = [r for r in ledger(_iso) if "is dead" in r["title"]]
    assert len(rows) == 1 and rows[0]["kind"] == "net" and "depose" in rows[0]["command"]
    said = [p.read_text(encoding="utf-8") for p in (_iso / "room").iterdir() if p.suffix != ".lock"]
    assert sum(x.count("\tzero-dead\t") for x in said) == 1


# ---------------------------------------------------------------- wake instead of take

def test_an_idle_zero_with_old_unread_traffic_is_woken_once():
    opened(pid="live")
    record(seen_off=net.log_size(), host_session="local_zero")
    net.append("msg", GEM, to=ZERO, text="a question", now=T0 + 60)

    def wakes():
        return [e for _, e in net.entries() if str(e.get("from")).startswith("net-wake@")]
    assert "it was woken" not in prompt("bbbbbbbb-1", now=T0 + 120) and not wakes()   # not idle yet
    out = prompt("bbbbbbbb-1")
    assert "it was woken" in out and "local_zero" in out
    prompt("cccccccc-1", now=LATE + 3600)
    assert len(wakes()) == 1 and wakes()[0]["to"] == ZERO and seat() == (ZERO, 1)


def test_fresh_unread_traffic_wakes_nobody():
    opened(pid="live")
    record(seen_off=net.log_size())
    net.append("msg", GEM, to=ZERO, text="just now", now=LATE - 60)
    assert "woken" not in prompt("bbbbbbbb-1")


# ---------------------------------------------------------------- the proof itself

def test_proof_of_death(tmp_path, monkeypatch):
    me = os.getpid()
    start = alive.contain.ctime(me)
    assert alive.proof(ZERO, {"pid": me, "pid_start": start}, HOST)[0] is False
    assert alive.proof(ZERO, {"pid": me, "pid_start": start - 500}, HOST)[0] is True     # the number was reused
    assert alive.proof(ZERO, {"pid": 2 ** 31 - 2}, HOST)[0] is True
    assert alive.proof(ZERO, {}, HOST)[0] is None
    assert alive.proof(ZERO, {"pid": 2 ** 31 - 2}, "OTHER")[0] is None                   # another computer
    monkeypatch.setattr(alive, "archived", lambda k, s: s == "gone")
    assert alive.proof(ZERO, {"session": "gone", "pid": me, "pid_start": start}, HOST)[0] is True


def test_a_restarted_session_found_in_the_agents_own_records_is_alive(tmp_path):
    d = tmp_path / ".claude" / "sessions"
    d.mkdir(parents=True)
    (d / "1.json").write_text(json.dumps({"pid": str(os.getpid()), "sessionId": "s-1",
                                          "startedAt": str(int(time.time() * 1000))}), encoding="utf-8")
    assert alive.registered("claude", "s-1", home=tmp_path) == os.getpid()
    assert alive.registered("claude", "s-2", home=tmp_path) is None


@pytest.mark.parametrize("kind,name,cmd,found", [
    ("claude", "claude.exe", [], True),
    ("claude", "node", ["node", "/usr/lib/node_modules/@anthropic-ai/claude-code/cli.js"], True),
    ("claude", "node", ["node", "server.js"], False),
    ("claude", "bash", ["bash", "claude-code"], False),
    ("codex", "codex", [], True),
    ("gemini", "node", ["node", "C:\\npm\\gemini-cli\\dist\\index.js"], True),
    ("opencode", "gorilla-opencode.exe", [], True),
])
def test_each_agent_is_recognized_by_its_adapter(kind, name, cmd, found):
    assert alive.is_host(name, cmd, alive.adapters()[kind]) is found


def test_idle_wake_checks_all_waiting_ids_together(monkeypatch):
    opened(pid="live")
    n = net.load_net()
    old = net.append("msg", GEM, to=ZERO, text="answered", now=T0 + 60)
    new = net.append("msg", GEM, to=ZERO, text="pending", now=T0 + 61)
    net.append("ack", ZERO, ref=old["id"], now=T0 + 62)
    net.append("ack", TWO, ref=new["id"], now=T0 + 63)
    lookups = []
    original = net._acked

    def checked(ids, me):
        lookups.append((ids, me))
        return original(ids, me)

    monkeypatch.setattr(net, "_acked", checked)
    assert net._wake_idle_zero(TWO, n, {"seen_off": net.log_size()}, LATE) == []
    assert not lookups
    assert net._wake_idle_zero(TWO, n, {"seen_off": 0}, LATE)
    assert lookups == [({old["id"], new["id"]}, ZERO)]
    wakes = [e for _, e in net.entries() if str(e.get("from")).startswith("net-wake@")]
    assert len(wakes) == 1 and "1 message(s)" in wakes[0]["text"]
