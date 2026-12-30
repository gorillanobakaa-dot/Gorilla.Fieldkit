"""G19.479 step 3: a list answer of exactly 100 checks is a cut answer; the pull request is read whole, never judged cut."""
import memhelp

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


def test_the_kept_answers_are_read_only_for_a_cut_list_and_hold_only_open_heads(tmp_path, monkeypatch):
    """2026-12-30: 4.5 MB of answers about merged pull requests was read at every look, with none open."""
    import json
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    done = [{"name": "x", "status": "COMPLETED", "conclusion": "SUCCESS"}] * 150

    def rows(oid, n):
        return [{"number": 1, "headRefOid": oid, "statusCheckRollup": [{"name": "x"}] * n}]
    p, reads, real = keeper.Ports(tmp_path), [], keeper.Ports._kept_whole
    monkeypatch.setattr(keeper.Ports, "_kept_whole", staticmethod(lambda: reads.append(1) or real()))
    p._whole_rollups(FakeGH(done), rows("merged", keeper.Ports.CUT))
    p._whole_rollups(FakeGH(done), rows("open", 3))
    p._whole_rollups(FakeGH(done), [])
    assert len(reads) == 1, "no cut list, no read"
    p._whole_rollups(FakeGH(done), rows("open", keeper.Ports.CUT))
    kept = json.loads((keeper.state_dir() / "rollups-whole.json").read_text(encoding="utf-8"))
    assert list(kept) == ["open"], "a head that is no longer open is not kept"


def test_the_end_of_the_diary_is_read_without_the_rest(tmp_path, monkeypatch):
    """2026-12-30: the whole diary, 7.3 MB, was held in memory for its last 400 lines at every round."""
    from fieldkit.cookbook import watch
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    diary = keeper.state_dir() / "keeper.jsonl"
    diary.write_text("".join('{"rule": "a", "what": "%06d %s"}\n' % (i, "x" * 200) for i in range(20000)), encoding="utf-8")
    for read in (lambda: watch.tail(diary, 5), lambda: keeper.last_actions(5)):
        got = read()
        assert len(got) == 5 and "019999" in str(got[-1])
        limit = diary.stat().st_size / 4
        assert memhelp.peak(read, limit) < limit, "the whole diary is held for five lines"
    assert watch.tail(tmp_path / "none.jsonl") == []


def test_the_module_for_run_jobs_is_loaded_only_when_one_waits(monkeypatch):
    """2026-12-30: every round loaded 4.5 MB of modules to look at jobs nobody had started."""
    import sys

    from fieldkit.lifecycle import tasks
    monkeypatch.setitem(sys.modules, "fieldkit.orchestrate_work", None)       # an import of it now raises
    monkeypatch.delattr(sys.modules["fieldkit"], "orchestrate_work", raising=False)
    assert tasks.collect_jobs({"T1": {"id": "T1", "status": "done", "job": "J1"}, "T2": {"id": "T2", "status": "started"}}) == []
