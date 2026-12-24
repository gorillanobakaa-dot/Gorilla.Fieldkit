"""fieldkit hub (I-54/I-55): the client signs every request the way the Hub checks it, reads "anything after N" and
moves its cursor, shows a hook line of a few bytes, and `zero send` bridges to the Hub and then wakes nobody.

A small fake Hub stands in for the Rust program: it checks the signature exactly as src/hub/src/members.rs does."""
import hashlib
import hmac
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fieldkit.hub import client

KEY = b"k" * 32


class FakeHub:
    def __init__(self):
        self.lines = []          # (id, text)
        self.said = []           # (member, form)
        self.refused = []
        hub = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _check(self, body):
                h = self.headers
                msg = (f"{h['X-Hub-Member']}\n{h['X-Hub-Time']}\n{h['X-Hub-Nonce']}\n{self.command}\n{self.path}\n"
                       .encode() + body)
                want = hmac.new(KEY, msg, hashlib.sha256).hexdigest()
                if h.get("X-Hub-Sig") != want:
                    hub.refused.append(self.path)
                    self._send(401, "signature")
                    return None
                return h["X-Hub-Member"]

            def _send(self, code, text):
                b = text.encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                who = self._check(b"")
                if who is None:
                    return
                q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
                after = int(q.get("after", 0))
                newest = hub.lines[-1][0] if hub.lines else 0
                reset = after > newest
                fresh = [ln for ln in hub.lines if ln[0] > (0 if reset else after)]
                last = fresh[-1][0] if fresh else (newest if reset else after)
                head = f"@ main={last} priv=0 on=2 check={q.get('chk', '-')}" + (" reset=1" if reset else "")
                self._send(200, "\n".join([head] + [f"{i} 15:00 {t}" for i, t in fresh]) + "\n")

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                who = self._check(body)
                if who is None:
                    return
                form = dict(urllib.parse.parse_qsl(body.decode()))
                hub.said.append((who, form))
                hub.lines.append((len(hub.lines) + 1, f"{who}: {form.get('text', '')}"))
                self._send(200, "sent" if form.get("to", "").startswith("@") else "ok")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.port = self.srv.server_address[1]

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def hub(tmp_path, monkeypatch):
    h = FakeHub()
    d = tmp_path / "hubdir"
    d.mkdir()
    (d / "members.key").write_text(KEY.hex())
    monkeypatch.setenv("FIELDKIT_HUB_DIR", str(d))
    monkeypatch.setenv("FIELDKIT_HUB_ADDR", f"127.0.0.1:{h.port}")
    monkeypatch.setenv("FIELDKIT_HUB_STATE", str(tmp_path / "state"))
    monkeypatch.setattr(client, "_zero_station", lambda: "claude:zzzz0000@L15")
    yield h
    h.close()


def test_a_signed_line_is_accepted_and_a_wrong_key_is_refused(hub):
    assert client.say("SITREP done 3", as_name="alpha") == "ok"
    assert hub.said[-1][0] == "alpha" and hub.said[-1][1]["text"] == "SITREP done 3"
    code, body = client.request("POST", "/net/say", form={"to": "#main", "text": "x"}, as_name="alpha", k=b"w" * 32)
    assert code == 401 and hub.refused, "a request signed with another key must be refused"


def test_read_moves_the_cursor_and_a_restarted_hub_is_read_from_the_start(hub, monkeypatch):
    client.say("one", as_name="alpha")
    client.say("two", as_name="bravo")
    got = client.read(as_name="alpha")
    assert [ln.split(" ", 2)[2] for ln in got["lines"]] == ["alpha: one", "bravo: two"]
    assert client.cursor("alpha") == (2, 0)
    assert client.read(as_name="alpha")["lines"] == [], "after N: nothing twice"
    hub.lines[:] = [(1, "ZERO: new run")]                # the Hub started again: ids begin at 1
    again = client.read(as_name="alpha")
    assert again["lines"] == ["1 15:00 ZERO: new run"], again


def test_after_a_restart_everything_is_asked_for_once_from_the_start(hub, monkeypatch):
    client.say("one", as_name="alpha")
    client.read(as_name="alpha")
    heads, answers = [], iter([{"reset": True, "lines": [], "main": 0, "priv": 0},
                               {"reset": True, "lines": ["1 all of it"], "main": 1, "priv": 0}])
    monkeypatch.setattr(client, "request", lambda *a, **k: heads.append(k["params"]) or (200, ""))
    monkeypatch.setattr(client, "parse_lines", lambda body: next(answers))
    assert client.read(as_name="alpha")["lines"] == ["1 all of it"] and len(heads) == 2 and heads[0] != heads[1]


def test_the_hook_line_is_a_few_bytes_and_says_when_a_comms_check_is_owed():
    got = {"lines": [f"{i} 15:00 alpha: " + "x" * 300 for i in range(9)], "more": 0, "owes": True, "check": "4"}
    text = client.hook_text(got)
    assert len(text.encode()) <= client.HOOK_MAX_BYTES
    assert "comms check 4" in text or text.endswith("fk hub read")
    short = client.hook_text({"lines": ["1 15:00 ZERO: go"], "more": 0, "owes": True, "check": "4"})
    assert short.startswith("HUB +1: 1 15:00 ZERO: go") and "comms check 4 open - fk hub answer" in short
    assert client.hook_text({"lines": [], "more": 0, "owes": False, "check": "-"}) == ""


def test_the_hook_is_silent_and_quick_when_the_net_is_down(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    (d / "members.key").write_text(KEY.hex())
    monkeypatch.setenv("FIELDKIT_HUB_DIR", str(d))
    monkeypatch.setenv("FIELDKIT_HUB_ADDR", "127.0.0.1:1")
    monkeypatch.setenv("FIELDKIT_HUB_STATE", str(tmp_path / "s"))
    assert client.hook_line() == ""
    assert client.bridge_send({"id": "M-1", "from": "a@x", "to": "*", "text": "hi"}) is False
    # the hook runs at every command: a room on this computer is given a moment, one behind the cable the whole limit
    waits = []

    def refuse(addr, timeout):
        waits.append(timeout)
        raise OSError("closed")
    monkeypatch.setattr("socket.create_connection", refuse)
    said = tmp_path / "s" / "down"                              # "it is down" is remembered: forget it, to be asked again
    said.unlink()
    assert client.hook_line() == ""
    said.unlink()
    monkeypatch.setenv("FIELDKIT_HUB_ADDR", "10.0.0.9:8099")
    assert client.hook_line() == ""
    assert waits == [client.LOCAL_KNOCK_S, client.HOOK_TIMEOUT_S] and client.LOCAL_KNOCK_S <= 0.1


def test_a_net_that_is_down_is_asked_once_a_minute(tmp_path, monkeypatch):
    env = {"FIELDKIT_HUB_STATE": str(tmp_path / "s")}
    asked = []
    monkeypatch.setattr(client, "up", lambda env=None, timeout=None: asked.append(1) or len(asked) > 1)
    assert not client._up_lately(env) and not client._up_lately(env) and len(asked) == 1
    assert client._up_lately(env, now=time.time() + client.DOWN_REST_S + 5) and len(asked) == 2


def test_member_names_and_zero():
    assert client.member_of_station("claude:ab12cd34@L15") == "claude:ab12cd34"
    assert client.member_of_station("claude:zz@L15", zero="claude:zz@L15") == "ZERO"
    assert client.member_of_station("odd name!@h") == "odd-name-"


def test_zero_send_is_bridged_to_the_hub_privately_or_on_main(hub):
    zero = "claude:zzzz0000@L15"
    assert client.bridge_send({"id": "M-7", "from": zero, "to": "claude:ab12cd34@L15", "text": "take PR 2"})
    who, form = hub.said[-1]
    assert who == "ZERO" and form["to"] == "@claude:ab12cd34" and form["text"] == "M-7 take PR 2"
    assert client.bridged("M-7"), "the hook does not show a bridged message a second time"
    assert client.bridge_send({"id": "M-8", "from": "claude:ab12cd34@L15", "to": "*", "text": "SITREP"})
    assert hub.said[-1][1]["to"] == "#main"
    assert client.bridge_send({"id": "M-9", "from": "claude:ab12cd34@L15", "to": "codex:cd@L15", "text": "hi"})
    assert hub.said[-1][1] == {**hub.said[-1][1], "to": "#main", "text": "@codex:cd M-9 hi"}


def test_zero_send_wakes_nobody_when_the_hub_carried_it(monkeypatch):
    from fieldkit.zero import net as zn
    monkeypatch.setattr(zn, "load_net", lambda: {"zero": {"station": "claude:zzzz0000@L15"}, "open": True})
    monkeypatch.setattr(zn, "is_open", lambda net: True)
    monkeypatch.setattr(zn, "entries", lambda off=0: [])
    monkeypatch.setattr(zn, "log_size", lambda: 0)
    monkeypatch.setattr(zn, "cfg", lambda net, k: 99)
    monkeypatch.setattr(zn, "load_stations", lambda: {"stations": {}})
    monkeypatch.setattr(zn, "append", lambda *a, **k: {"id": "M-1", "from": a[1], "to": k.get("to"), "text": k.get("text")})
    monkeypatch.setattr(zn, "_ledger", lambda e, o: None)
    monkeypatch.setattr(zn, "_push", lambda *a, **k: [])
    woke = []
    monkeypatch.setattr(client, "bridge_send", lambda e, env=None: True)
    r = zn.send("claude:zzzz0000@L15", "go", to="claude:ab12cd34@L15", wake=lambda *a: woke.append(a) or {"ok": True})
    assert woke == [], "posted to the Hub: the reader pulls it, nobody is woken"
    assert any(p.get("channel") == "hub" for p in r["pushed"])
    monkeypatch.setattr(client, "bridge_send", lambda e, env=None: False)
    zn.send("claude:zzzz0000@L15", "go", to="claude:ab12cd34@L15", wake=lambda *a: woke.append(a) or {"ok": True})
    assert len(woke) == 1, "no Hub: the old wake still reaches the session"


def test_read_works_out_the_member_once_and_agents_table_is_read_once(monkeypatch):
    """G19.48: read() hands its member name to request(); agents.yaml is parsed once per process."""
    calls = []
    monkeypatch.setattr(client, "member", lambda as_name=None, env=None: calls.append(1) or "m")
    monkeypatch.setattr(client, "cursor", lambda name, env=None: (0, 0))
    monkeypatch.setattr(client, "key", lambda env=None: KEY)
    monkeypatch.setattr(client, "address", lambda env=None: "127.0.0.1:1")
    with pytest.raises(Exception):
        client.read()
    assert len(calls) == 1
    client._AGENTS.clear()
    first = client._agents()
    assert client._agents() is first
