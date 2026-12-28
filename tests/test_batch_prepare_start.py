"""G19.476: the keeper starts the second `batch run` while a tested batch is open; once per tested head and green set."""
from fieldkit.lifecycle import keeper
from fieldkit.method import batchwatch


def _prs(a_head="aaaaaaaa"):
    g = [{"number": n, "headRefOid": str(n) * 8, "headRefName": f"fix/{n}", "baseRefName": "main",
          "autoMergeRequest": {"mergeMethod": "MERGE"}, "mergeStateStatus": "BEHIND", "labels": []} for n in (1, 2)]
    return g + [{"number": 9, "headRefOid": a_head, "headRefName": "night/batch-x", "title": "batch x: 2 PRs", "labels": []}]


class Port:
    def __init__(self):
        self.prepared = 0

    def batch_prepare(self):
        self.prepared += 1
        return {"ok": True, "pid": 1}


def test_an_open_tested_batch_gives_prepare_and_the_keeper_starts_it_once_per_head(monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", "")
    d = batchwatch.decide(_prs(), parked=lambda b: False, eager=True, alive=lambda p: False)
    assert d["action"] == "run" and d["a_head"] == "aaaaaaaa", d
    p, st = Port(), {}
    waiting = [x for x in _prs() if x["number"] in (1, 2)]
    assert keeper._batch_go(p, {}, st, d, waiting, 0) and p.prepared == 1
    assert keeper._batch_go(p, {}, st, d, waiting, 0) == [] and p.prepared == 1, "already started for this head and set"
    assert keeper._batch_go(p, {}, st, dict(d, a_head="bbbbbbbb"), waiting, 0) and p.prepared == 2


def test_the_preparing_run_leaves_the_holders_marker(monkeypatch, tmp_path):
    monkeypatch.setattr(batchwatch, "_dir", lambda: tmp_path)
    assert batchwatch.start("repo", spawn=lambda argv: 77, marker=False)["pid"] == 77
    assert not (tmp_path / "batch-inflight.json").exists()
    batchwatch.start("repo", spawn=lambda argv: 78)
    assert (tmp_path / "batch-inflight.json").exists()
