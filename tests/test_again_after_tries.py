"""G19.556: a free place starts a used-up row again at once when main moved since its last try."""
from fieldkit.lifecycle import slotfill

ROW = {"row": "G1.1", "what": "w", "state": "OPEN"}


class P:
    def __init__(self, head=""):
        self.head = head

    def main_head(self):
        return self.head


def _run(monkeypatch, rows, head):
    monkeypatch.setattr(slotfill, "_still_free", lambda p, ctx, g, rws, w: g)
    waits, acts = {}, []
    got = slotfill._fresh_looks(P(head), {"now": 100}, [(1, ROW)], rows, waits, 4, acts)
    return got, waits, acts


def _used(**kw):
    return {"G1.1": {"tries": 4, "looked": slotfill.row_mark(P(), ROW), "look_head": "aaaa1111bbbb", **kw}}


def test_main_moved_starts_and_journals(monkeypatch):
    rows = _used()
    got, _, acts = _run(monkeypatch, rows, "cccc2222dddd")
    assert [r["row"] for r in got] == ["G1.1"]
    assert rows["G1.1"]["tries"] == 0 and rows["G1.1"]["look_head"] == "cccc2222dddd"
    assert acts[0]["key"] == "again-after-tries" and "aaaa1111bb" in acts[0]["what"] and "cccc2222dd" in acts[0]["what"]


def test_main_not_moved_waits_with_reason(monkeypatch):
    rows = _used()
    got, waits, acts = _run(monkeypatch, rows, "aaaa1111bbbb")
    assert got == [] and acts == [] and rows["G1.1"]["tries"] == 4
    assert waits["G1.1"] == "tried 4 times; main has not changed since; next look when main moves"


def test_release_waiting_row_is_not_started(monkeypatch):
    rows = _used(blocked_why="waits for release 0.12.4")
    got, waits, _ = _run(monkeypatch, rows, "cccc2222dddd")
    assert got == [] and rows["G1.1"]["tries"] == 4 and "G1.1" not in waits
