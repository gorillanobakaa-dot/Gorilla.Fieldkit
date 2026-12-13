"""The witness file: only a fresh or stale heartbeat of this Zero, signed here, is a vote."""
from fieldkit.zero import witness

NET = {"net": "open", "epoch": 3, "zero": {"station": "claude:a@H"}}
KEY = b"k" * 32
T = 1_800_000_000.0


class Device:
    data = b""

    def __call__(self, command, data=b""):
        if data:
            self.data = data
            return 0, ""
        return (0, self.data.decode()) if self.data else (1, "no such file")


def test_a_stale_heartbeat_votes_gone_and_a_fresh_one_does_not():
    d = Device()
    assert witness.vote(NET, T, d, KEY) is None
    assert witness.beat(NET, T, d, KEY) == ""
    assert witness.vote(NET, T + 60, d, KEY) is False
    assert witness.vote(NET, T + 3 * 3600, d, KEY) is True


def test_another_zero_another_key_or_a_dead_device_is_no_vote():
    d = Device()
    witness.beat(NET, T, d, KEY)
    late = T + 3 * 3600
    assert witness.vote(dict(NET, epoch=4), late, d, KEY) is None
    assert witness.vote(NET, late, d, b"x" * 32) is None

    def off(command, data=b""):
        raise OSError("unreachable")
    assert witness.vote(NET, late, off, KEY) is None
    assert "witness not written" in witness.beat(NET, T, off, KEY)
