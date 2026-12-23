"""Cable.push: a message for a station on this computer makes no call to the paired computers."""
from fieldkit.zero import channels as ch
from fieldkit.zero import net


def _cable(calls):
    def call(msg, device=None, timeout=None):
        calls.append(device)
        return {"ok": True}
    return ch.Cable(household=lambda: {}, call=call)


def test_local_station_gets_no_cable_call(monkeypatch):
    monkeypatch.setattr(net, "machine", lambda: "L15")
    calls = []
    cab = _cable(calls)
    monkeypatch.setattr(cab, "devices", lambda: ["VAIO"])
    assert cab.push({"to": "claude:ab12@L15", "text": "x"}, {}) == []
    assert calls == []


def test_remote_station_and_broadcast_still_go_over_the_cable(monkeypatch):
    monkeypatch.setattr(net, "machine", lambda: "L15")
    calls = []
    cab = _cable(calls)
    monkeypatch.setattr(cab, "devices", lambda: ["VAIO"])
    cab.push({"to": "claude:ab12@VAIO", "text": "x"}, {})
    cab.push({"to": "*", "text": "x"}, {})
    assert calls == ["VAIO", "VAIO"]
