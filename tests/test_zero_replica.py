"""The state of a Zero reaches the other computer and is merged when that computer takes the seat."""
import pytest

from fieldkit.zero import anchor, pace, replica


class Cable:
    def __init__(self):
        self.pushed = []

    def devices(self):
        return ["peer"]

    def push(self, entry, net):
        self.pushed.append(entry)
        return [{"channel": "cable", "target": "peer", "ok": True}]


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    monkeypatch.setenv("FIELDKIT_ZERO_DIR", str(tmp_path / "zero"))
    monkeypatch.setattr(anchor, "net_facts", lambda: {"orders": []})
    monkeypatch.setattr(pace, "ssh_devices", lambda *a, **k: [])


def test_a_snapshot_is_sent_once_and_merged_once(tmp_path, monkeypatch):
    data = anchor.load()
    data["order"] = ["never lose this"]
    data["job"] = {"s1": {"brief": "b", "state": "started"}}
    anchor.save(data)
    cable = Cable()
    for _ in range(2):
        assert replica.publish({"zero": {"station": "claude:a@H"}, "status": "open"}, cable) == ""
    assert len(cable.pushed) == 1
    monkeypatch.setenv("FIELDKIT_ZERO_DIR", str(tmp_path / "other"))
    replica.store(dict(cable.pushed[0], from_host="H"))
    assert replica.adopt() == 1 and replica.adopt() == 0
    got = anchor.load()
    assert got["order"] == ["never lose this"] and "s1" in got["job"]


def test_a_damaged_snapshot_is_refused():
    cable = Cable()
    replica.publish({"zero": {"station": "claude:a@H"}, "status": "open"}, cable)
    bad = dict(cable.pushed[0], data=dict(cable.pushed[0]["data"], sha="0" * 64))
    with pytest.raises(ValueError):
        replica.store(bad)
