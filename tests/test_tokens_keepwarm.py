import json
import time

from fieldkit.tokens import keepwarm as k


def test_keepalive_body_one_token_no_stream():
    b = json.loads(k.keepalive_body(json.dumps({"messages": [], "max_tokens": 9, "stream": True, "thinking": {}})))
    assert b["max_tokens"] == 1 and b["stream"] is False and "thinking" not in b
    assert k.keepalive_body(b"{}") is None and k.keepalive_body(b"x") is None


def test_due_schedule_and_idle_stop():
    s = k.State()
    assert s.due() is None
    s.note("/v1/messages", {}, b"{}")
    t = s.seen
    assert s.due(t + 10) is None
    assert s.due(t + k.WARM_AFTER_S + 1) is not None
    assert s.due(t + k.WARM_AFTER_S + 2) is None            # next one only after the second interval
    s.pings = k.MAX_PINGS
    assert s.due(t + 800) is None                           # bounded cost
    assert s.due(t + k.IDLE_STOP_S + 1) == "stop"


def test_ping_records_tokens_only(tmp_path):
    s = k.State()
    s.note("/v1/messages", {"x-api-key": "SECRET"}, json.dumps({"messages": []}).encode())
    s.seen -= k.WARM_AFTER_S + 5
    led = tmp_path / "l.jsonl"
    post = lambda h, p, hd, body: (200, [], json.dumps({"usage": {"cache_read_input_tokens": 1000000}}).encode())
    row = k.ping_once(s, post=post, ledger=led)
    assert row["usd"] == k.READ_PRICE_PER_MTOK
    assert "SECRET" not in led.read_text() and "messages" not in led.read_text()
    assert k.day_cost(path=led)["pings"] == 1


def test_off_by_default_and_serve_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(k, "switch_file", lambda: tmp_path / "s.json")
    assert not k.is_on() and k.main(["serve"]) == 1
    k.set_on(True)
    assert k.is_on()


def test_binds_loopback_only():
    import inspect
    assert '("127.0.0.1", port)' in inspect.getsource(k.serve)
