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


def test_a_shorter_log_is_read_again_from_the_start():
    _add(MSG)
    assert net.unacked({}, 0)
    net.log_path().write_text("", encoding="utf-8")
    _add({"kind": "msg", "id": "m9", "want_ack": True, "data": {"expect": ["z@h"]}})
    assert [u["entry"]["id"] for u in net.unacked({}, 0)] == ["m9"]
