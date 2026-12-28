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
