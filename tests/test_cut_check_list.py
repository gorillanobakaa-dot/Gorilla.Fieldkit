"""G19.479 step 3: a list answer of exactly 100 checks is a cut answer; the pull request is read whole, never judged cut."""
from fieldkit.lifecycle import keeper


class FakeGH:
    slug = "o/r"

    def __init__(self, whole):
        self.whole, self.asked = whole, []

    def _json(self, *a):
        self.asked.append(a)
        if isinstance(self.whole, Exception):
            raise self.whole
        return {"statusCheckRollup": self.whole}


def _rows():
    return [{"number": 1, "statusCheckRollup": [{"name": "x"}] * keeper.Ports.CUT},
            {"number": 2, "statusCheckRollup": [{"name": "x"}] * 3}]


def test_a_cut_list_is_read_whole_and_a_short_one_is_not(tmp_path):
    p = keeper.Ports(tmp_path)
    rows, g = _rows(), FakeGH([{"name": "x"}] * 280)
    assert len(rows[0]["statusCheckRollup"]) == 100
    p._whole_rollups(g, rows)
    assert len(rows[0]["statusCheckRollup"]) == 280 and len(rows[1]["statusCheckRollup"]) == 3
    assert [a[2] for a in g.asked] == ["1"]


def test_a_failed_whole_read_leaves_no_verdict(tmp_path):
    rows = _rows()
    keeper.Ports(tmp_path)._whole_rollups(FakeGH(OSError("down")), rows)
    assert rows[0]["statusCheckRollup"] == []


def test_a_settled_whole_answer_is_kept_by_head_and_a_running_one_is_not(tmp_path, monkeypatch):
    # G19.508: 13 `gh pr view` a round came from reading the same finished heads again
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    done = [{"name": "x", "status": "COMPLETED", "conclusion": "SUCCESS"}] * 150
    running = done + [{"name": "y", "status": "IN_PROGRESS"}]

    def rows(oid):
        return [{"number": 1, "headRefOid": oid, "statusCheckRollup": [{"name": "x"}] * keeper.Ports.CUT}]
    p = keeper.Ports(tmp_path)
    g1 = FakeGH(done)
    p._whole_rollups(g1, rows("aaa"))
    g2 = FakeGH(done)
    again = rows("aaa")
    p._whole_rollups(g2, again)
    assert len(g1.asked) == 1 and g2.asked == [] and len(again[0]["statusCheckRollup"]) == 150
    g3 = FakeGH(running)
    p._whole_rollups(g3, rows("bbb"))
    g4 = FakeGH(running)
    p._whole_rollups(g4, rows("bbb"))
    assert len(g3.asked) == 1 and len(g4.asked) == 1       # still running: asked every round


def test_an_unsettled_cut_list_is_read_whole_once_a_round(tmp_path):
    """G19.511 step 3: the first look and the look between rules ask `gh pr view` once per head in one round."""
    from fieldkit.lifecycle import slotfill
    g = FakeGH([{"status": "IN_PROGRESS"}])
    rows = lambda: [{"number": 1, "headRefOid": "aaa", "statusCheckRollup": [{"name": "x"}] * keeper.Ports.CUT}]
    slotfill.round_begin()
    try:
        p = keeper.Ports(tmp_path)
        p._whole_rollups(g, rows())
        p._whole_rollups(g, rows())
    finally:
        slotfill.round_end()
    assert len(g.asked) == 1
