"""The machine reader delivers once to each eligible station and never acknowledges on its behalf."""
import json
import os

import pytest

from fieldkit.peers import ear_hub, ear_keep, ear_wake, link_relay
from fieldkit.zero import net

A, B = "claude:a@H", "claude:b@H"


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "net"))
    monkeypatch.setattr(net, "machine", lambda: "H")
    net.save_stations({"stations": {A: {"ear_since": 0}, B: {"ear_since": 0},
                                   "x@H": {"ear_since": 0, "off": True}, "far@R": {"ear_since": 0}}})
    return net.log_path()


def note(key, to, sender="other@H"):
    return (json.dumps({"id": key, "kind": "msg", "from": sender, "to": to, "want_ack": True,
                        "text": key, "ts": 1}) + "\n").encode()


def test_single_reader_keeps_addressing_cursors_and_torn_tail(registry):
    complete = note("first", A) + note("both", "*") + note("echo", "*", A) + note("alias", "claude:b")
    tail = note("last", A)
    registry.write_bytes(complete + tail[:-1])
    reader = ear_hub.Reader()
    try:
        reader.reconcile()
        assert set(reader.active) == {A, B}
        assert all(link_relay.ear_read(s)["pid"] == os.getpid() for s in (A, B))
        reader.deliver()
        assert link_relay.ear_read(A)["off"] == len(complete)
        assert link_relay.ear_read(B)["off"] == len(complete)
        with registry.open("ab") as f:
            f.write(tail[-1:])
        reader.deliver()
        reader.deliver()
    finally:
        reader.close()
    a, b = [link_relay.ear_log(s).read_text(encoding="utf-8") for s in (A, B)]
    assert a.count("NET MESSAGE") == 3 and all(f"NET MESSAGE {k} " in a for k in ("first", "both", "last"))
    assert b.count("NET MESSAGE") == 3 and all(f"NET MESSAGE {k} " in b for k in ("both", "echo", "alias"))
    assert "pid" not in link_relay.ear_read(A)
    assert registry.read_bytes() == complete + tail


def test_a_session_that_is_gone_has_no_listener_until_it_checks_in_again(registry, monkeypatch):
    """2026-12-24: 1,462 stations had a listener and 13 of them a live session."""
    asked, dead, now = [], {A}, 1_000_000.0
    monkeypatch.setattr(net, "_GONE", {})
    monkeypatch.setattr(net.alive, "proof", lambda s, rec, here: asked.append(s) or (s in dead, ""))
    old = {"ear_since": 0, "ttl": 60, "lease_until": now - 600, "last": 1}
    names = {A: dict(old), B: dict(old), "claude:new@H": dict(old, lease_until=now + 1)}
    assert net.gone_stations(names, now) == {A} and asked == [A, B]              # a session heard just now is not asked
    assert net.gone_stations(names, now + 59) == {A} and asked == [A, B]
    assert net.gone_stations(names, now + 60) == {A} and asked == [A, B, B]
    monkeypatch.setattr(ear_hub.time, "time", lambda: now)
    registry.write_bytes(note("all", "*"))
    net.save_stations({"stations": names})
    reader = ear_hub.Reader()
    try:
        reader.reconcile()
        assert set(reader.active) == {B, "claude:new@H"}
        names[A].update(last=2, lease_until=now + 60)
        net.save_stations({"stations": names, "n": 1})
        reader.reconcile()
        assert set(reader.active) == set(names)
    finally:
        reader.close()
    dead.clear()                                          # it came back, and is silent again with a live process
    names[A].update(last=3, lease_until=now - 600)
    assert net.gone_stations(names, now + 61) == set()


def test_a_session_that_is_gone_is_not_woken(registry, monkeypatch):
    now = 1_000_000.0
    lapsed = {"ttl": 60, "lease_until": now - 600, "last": 1}
    net.save_stations({"stations": {A: dict(lapsed), B: dict(lapsed)}})
    registry.write_bytes(b"".join(json.dumps({**json.loads(note(k, to)), "ts": now - 3000}).encode() + b"\n"
                                  for k, to in (("a", A), ("b", B))))
    monkeypatch.setattr(net, "_GONE", {})
    monkeypatch.setattr(net, "offset_since", lambda t: 0)
    monkeypatch.setattr(net.alive, "proof", lambda s, rec, here: (s == A, ""))
    assert [w["station"] for w in ear_wake.scan(now)[1]] == [B]


def test_a_batch_of_proofs_reads_the_agents_own_records_once(tmp_path, monkeypatch):
    f = tmp_path / "one.json"
    f.write_text(json.dumps({"sessionId": "s1", "pid": os.getpid()}), encoding="utf-8")
    monkeypatch.setattr(net.alive, "adapters", lambda: {"claude": {"registry": "*.json"}})
    with net.alive.snapshot():
        assert net.alive.registered("claude", "s1", tmp_path) == os.getpid()
        f.unlink()
        assert net.alive.registered("claude", "s1", tmp_path) == os.getpid()
    assert net.alive.registered("claude", "s1", tmp_path) is None


def test_one_failed_output_does_not_ack_or_lose_the_other(registry, monkeypatch):
    registry.write_bytes(note("retry", "*"))
    reader = ear_hub.Reader()
    write = ear_hub._write

    def fail_a(station, lines):
        if station == A:
            raise OSError("full disk")
        write(station, lines)

    try:
        reader.reconcile()
        with monkeypatch.context() as m:
            m.setattr(ear_hub, "_write", fail_a)
            reader.deliver()
        assert link_relay.ear_read(A)["off"] == 0
        assert link_relay.ear_read(B)["off"] == registry.stat().st_size
        reader.deliver()
        net.save_stations({"stations": {A: {"off": True}, B: {"ear_since": 0}}})
        reader.reconcile()
        assert set(reader.active) == {B}
        assert "pid" not in link_relay.ear_read(A)
    finally:
        reader.close()
    for s in (A, B):
        assert link_relay.ear_log(s).read_text(encoding="utf-8").count("NET MESSAGE retry ") == 1


def test_manager_and_checkin_share_one_lifetime_claim(registry, monkeypatch):
    def during_round():
        assert ear_hub.ensure(A)["pid"] == os.getpid()
        assert ear_hub.ensure(B)["pid"] == os.getpid()
        assert ear_keep.run(once=True) == 2

    monkeypatch.setattr(ear_keep, "one_round", during_round)
    monkeypatch.setattr(ear_hub.Reader, "tick", lambda self: None)
    monkeypatch.setattr(link_relay, "start_ear", lambda *a, **kw: pytest.fail("already owned"))
    assert ear_keep.run(once=True) == 0
    assert ear_hub.owner(A) is None


def test_checkins_coalesce_while_the_reader_starts(registry, monkeypatch):
    starts = []
    monkeypatch.setattr(ear_keep, "_pid_alive", lambda p: p == 123)
    monkeypatch.setattr(link_relay, "start_ear",
                        lambda st, shared: starts.append((st, shared)) or {"pid": 123, "log": "x"})
    assert ear_hub.ensure(A)["pid"] == 123
    assert ear_hub.ensure(B) is None
    assert starts == [(A, True)]
