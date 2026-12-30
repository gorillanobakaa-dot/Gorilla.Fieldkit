"""unacked and _acked read only the log lines added since the last call."""
import json

import pytest

from fieldkit.zero import net


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path))


def _add(*rows):
    net.log_path().parent.mkdir(parents=True, exist_ok=True)
    with open(net.log_path(), "a", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


MSG = {"kind": "msg", "id": "m1", "want_ack": True, "data": {"expect": ["a@h", "b@h"]}}


def test_unacked_counts_acks_and_retries_and_reads_each_line_once(monkeypatch):
    _add(MSG, {"kind": "retry", "ref": "m1"}, {"kind": "ack", "ref": "m1", "from": "a@h"})
    assert net.unacked({}, 0) == [{"entry": MSG, "missing": ["b@h"], "attempts": 2}]
    starts = []
    real = net.iter_entries
    monkeypatch.setattr(net, "iter_entries", lambda off=0, *a: starts.append(off) or real(off, *a))
    _add({"kind": "ack", "ref": "m1", "from": "b@h"})
    assert net.unacked({}, 0) == []
    assert starts and starts[0] > 0                       # not from the start of the log
    assert net._acked({"m1", "m2"}, "b@h") == {"m1"}


def _crowd(messages, stations):
    who = [f"claude:{n:08x}@a-computer" for n in range(stations)]
    _add(*({"kind": "msg", "id": f"m{n}", "want_ack": True, "data": {"expect": who}} for n in range(messages)))
    return who


def test_each_message_to_everyone_does_not_repeat_every_name():
    """2026-12-30: 969 messages to all named 1,479 stations 78,324 times: 3.8 MB read and written for each new ack."""
    who = _crowd(50, 200)
    _add({"kind": "ack", "ref": "m7", "from": who[0]})
    got = {u["entry"]["id"]: u for u in net.unacked({}, 0)}
    assert len(got) == 50 and got["m7"]["missing"] == who[1:] and got["m8"]["missing"] == who
    assert got["m7"]["entry"]["data"]["expect"] == who, "whoever reads a message gets the names"
    assert (net.coord() / "NET.acks.json").stat().st_size < net.log_path().stat().st_size / 5


def test_the_index_of_an_older_fieldkit_is_taken_over_without_reading_the_log(monkeypatch):
    who = _crowd(3, 4)
    _add({"kind": "ack", "ref": "m1", "from": who[2]}, {"kind": "retry", "ref": "m1"})
    before, new = net.unacked({}, 0), net.coord() / "NET.acks.json"
    idx = json.loads(new.read_text(encoding="utf-8"))
    del idx["who"]
    idx["wanting"] = [u["entry"] for u in before]
    old = new.with_name("NET.ackindex.json")
    old.write_text(json.dumps(idx), encoding="utf-8")
    new.unlink()
    starts, real = [], net.iter_entries
    monkeypatch.setattr(net, "iter_entries", lambda off=0, *a: starts.append(off) or real(off, *a))
    assert net.unacked({}, 0) == before and starts == [idx["off"]]
    assert new.exists() and not old.exists()
    _add(*({"kind": "ack", "ref": "m1", "from": s} for s in who))
    assert [u["entry"]["id"] for u in net.unacked({}, 0)] == ["m0", "m2"]
    assert [e["id"] for e in net._ack_index()["wanting"]] == ["m0", "m2"], "an answered message leaves the file"


def test_a_shorter_log_is_read_again_from_the_start():
    _add(MSG)
    assert net.unacked({}, 0)
    net.log_path().write_text("", encoding="utf-8")
    _add({"kind": "msg", "id": "m9", "want_ack": True, "data": {"expect": ["z@h"]}})
    assert [u["entry"]["id"] for u in net.unacked({}, 0)] == ["m9"]
