"""The machine reader delivers once to each eligible station and never acknowledges on its behalf."""
import json
import os

import pytest

from fieldkit.peers import ear_hub, ear_keep, link_relay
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
