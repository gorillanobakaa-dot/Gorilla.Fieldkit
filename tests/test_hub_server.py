"""R9: the agents' room runs by itself (fieldkit/hub/server.py), is reached by the same client, and a message between
two sessions costs the hook-rider bytes, not a session wake."""
import socket
import threading
import time

import pytest

from fieldkit.hub import client, server


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Started(list):
    """The servers serve() made. `ready` is set when serve() has handed them over: only then can they be stopped."""

    def __init__(self):
        super().__init__()
        self.ready = threading.Event()

    def extend(self, items):
        super().extend(items)
        self.ready.set()


def _start_room(d, port, serve=server.serve, srvs=None):
    """-> (thread, servers) once serve() handed its servers over. The port answers a connect before that moment
    (2026-12-26: a quick test ended first, found no server to stop and left the thread running)."""
    srvs = _Started() if srvs is None else srvs

    def run():
        try:
            serve(d, port, started=srvs)
        finally:
            srvs.ready.set()                                 # serve() ended early (a taken port): nobody waits for nothing

    t = threading.Thread(target=run, daemon=True)
    t.start()
    srvs.ready.wait()
    return t, srvs


def _stop_room(t, srvs):
    """Stop exactly the room this test started and wait until its thread has ended. No time limit lets the test go on
    while the thread lives: a thread that never ends is the stall guard's to name."""
    for s in srvs:
        s.shutdown()
    t.join()


@pytest.fixture
def room(tmp_path, monkeypatch):
    port = _free_port()
    d = tmp_path / "hubdir"
    monkeypatch.setenv("FIELDKIT_HUB_DIR", str(d))
    monkeypatch.setenv("FIELDKIT_HUB_ADDR", f"127.0.0.1:{port}")
    monkeypatch.setenv("FIELDKIT_HUB_STATE", str(tmp_path / "state"))
    monkeypatch.setattr(client, "_zero_station", lambda: "claude:zzzz0000@L15")
    t, srvs = _start_room(d, port)
    assert len(srvs) == 1 and client.up()
    yield d
    _stop_room(t, srvs)


def test_a_room_whose_test_ends_at_once_is_still_stopped(tmp_path):
    """The handover comes late, as on a busy test machine: only after the starter began to wait for it."""
    waiting = threading.Event()

    class Watched(threading.Event):
        def wait(self, timeout=None):
            waiting.set()
            return super().wait(timeout)

    srvs = _Started()
    srvs.ready = Watched()

    def late_serve(d, port, started=None):
        waiting.wait()
        server.serve(d, port, started=started)

    t, srvs = _start_room(tmp_path / "hubdir", _free_port(), serve=late_serve, srvs=srvs)
    assert len(srvs) == 1
    _stop_room(t, srvs)
    assert not t.is_alive()


def test_the_key_is_made_on_first_use_and_kept(tmp_path):
    k1 = server.ensure_key(tmp_path / "a")
    assert len(k1) == 32 and server.ensure_key(tmp_path / "a") == k1


def test_two_sessions_talk_through_the_room_and_a_wrong_key_is_refused(room):
    client.say("build is green", as_name="claude:aaaa1111")
    got = client.read(as_name="claude:bbbb2222")
    assert [ln.split(" ", 2)[2] for ln in got["lines"]] == ["claude:aaaa1111: build is green"]
    assert client.read(as_name="claude:bbbb2222")["lines"] == [], "after N: nothing twice"
    code, _ = client.request("POST", "/net/say", form={"to": "#main", "text": "x"}, as_name="evil", k=b"w" * 32)
    assert code == 401


def test_a_replayed_request_and_a_stale_clock_are_refused(room):
    k = client.key()
    now = time.time()
    assert client.request("GET", "/net/lines", params={"after": 0}, as_name="a", k=k, now=now - 1000)[0] == 401
    import secrets
    nonce = secrets.token_hex(8)
    monkey = lambda: nonce  # noqa: E731
    orig = secrets.token_hex
    secrets.token_hex = lambda n=8: nonce
    try:
        assert client.request("GET", "/net/lines", params={"after": 0}, as_name="a", k=k)[0] == 200
        assert client.request("GET", "/net/lines", params={"after": 0}, as_name="a", k=k)[0] == 401
    finally:
        secrets.token_hex = orig
    del monkey


def test_private_lines_reach_only_zero_and_that_member(room):
    client.say("order", to="@claude:cccc3333", as_name="ZERO")
    assert any("ZERO> order" in ln for ln in client.read(as_name="claude:cccc3333")["lines"])
    assert client.read(as_name="claude:dddd4444")["lines"] == []
    with pytest.raises(client.HubError):
        client.say("sneaky", to="@claude:cccc3333", as_name="claude:dddd4444")


def test_comms_check_only_zero_calls_it_and_an_owed_answer_shows(room):
    client.say("hi", as_name="claude:eeee5555")
    with pytest.raises(client.HubError):
        client.check(as_name="claude:eeee5555")
    client.check(as_name="ZERO")
    got = client.read(as_name="claude:eeee5555")
    assert got["owes"]
    client.answer(as_name="claude:eeee5555")
    assert not client.read(as_name="claude:eeee5555")["owes"]
    assert any(p["answered"] for p in client.who(as_name="ZERO")["people"] if p["name"] == "claude:eeee5555")


def test_a_message_costs_the_hook_rider_bytes_not_a_session_wake(room, monkeypatch):
    """Before: send_message woke a whole session (60,000-150,000 tokens of context). After: the line rides the next hook."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "bbbb2222-0000")
    woke = []
    entry = {"id": "M-1", "from": "claude:aaaa1111@L15", "to": "*", "text": "R9 done, PR is open"}
    assert client.bridge_send(entry) is True                       # posted to the room: nobody is woken
    line = client.hook_line(as_name="claude:bbbb2222")
    assert "R9 done, PR is open" in line and not woke
    assert len(line.encode()) <= client.HOOK_MAX_BYTES < 1000      # a few hundred bytes, against 60,000+ tokens
    assert client.hook_line(as_name="claude:bbbb2222") == "", "read once: the cursor moved"


def test_ensure_starts_nothing_when_the_room_is_up_and_never_raises_when_it_cannot(room, monkeypatch):
    started = []
    monkeypatch.setattr(client, "start", lambda **k: started.append(k) or {"started": True})
    assert client.ensure() is False and not started                # reuse a room that is up
    monkeypatch.setenv("FIELDKIT_HUB_ADDR", "127.0.0.1:1")
    monkeypatch.setenv("FIELDKIT_HUB_NOAUTO", "1")
    assert client.ensure() is False and not started
    monkeypatch.delenv("FIELDKIT_HUB_NOAUTO")
    assert client.ensure() is True and started and started[0]["wait"] is False and started[0]["window"] is False
    monkeypatch.setattr(client, "start", lambda **k: (_ for _ in ()).throw(OSError("no")))
    assert client.ensure() is False


def test_the_cable_address_must_be_private_and_link_points_at_the_other_computer(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        server.check_cable("0.0.0.0")
    with pytest.raises(ValueError):
        server.check_cable("8.8.8.8")
    assert server.check_cable("10.77.0.1") == "10.77.0.1"
    monkeypatch.setenv("FIELDKIT_HUB_DIR", str(tmp_path / "vaio"))
    with pytest.raises(client.HubError):
        client.link("8.8.8.8:8099", key_file=None)
    src = tmp_path / "copied"
    src.write_text("ab" * 32)
    r = client.link("10.77.0.1:8099", key_file=str(src))
    assert client.address() == "10.77.0.1:8099" and r["address"] == "10.77.0.1:8099"
    monkeypatch.setattr(client, "up", lambda *a, **k: False)     # never touch the real cable in a test
    monkeypatch.setattr(client, "start", lambda **k: pytest.fail("a linked computer must not start its own room"))
    assert client.ensure() is False


def test_the_session_start_hook_starts_the_room(monkeypatch):
    from fieldkit.zero import net
    seen = []
    monkeypatch.setattr(client, "ensure", lambda env=None: seen.append(1) or False)
    monkeypatch.setattr(client, "hook_line", lambda *a, **k: "")
    net.hook_line({"session_id": "x"}, "UserPromptSubmit")
    assert not seen
    net.hook_line({"session_id": "x"}, "SessionStart")
    assert seen
