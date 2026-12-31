"""G19.558 step 2: the keeper rule notice_pairs feeds the two pair kinds (merged pull request still waiting, closed job
the anchor still lists as open) into notice.record. Fakes stand at the edges: row files, the kept pull-request copy,
Zero's anchor ledger. No GitHub question, no network."""
import json

from fieldkit.cookbook import watch
from fieldkit.lifecycle import keeper
from fieldkit.method import notice
from fieldkit.lifecycle import prmirror
from fieldkit.zero import anchor


LINE = "\n7\tMERGED\th7\tb7\t2026-12-28T10:00:00Z\tmain\t0"


class _P:
    repo = "unused"


def _run(monkeypatch, tmp_path, rows, book, ledger, open_ids, cfg=None):
    recorded = []
    monkeypatch.setattr(notice, "rows_of", lambda root: rows)
    monkeypatch.setattr(notice, "record", lambda found, path=None: recorded.extend(f["id"] for f in found) or [f["id"] for f in found])
    monkeypatch.setattr(prmirror, "path", lambda: tmp_path / "pr-lines.json")
    monkeypatch.setattr(prmirror, "load", lambda p: {s: {"lines": LINE, "whole": True} for s in book})
    monkeypatch.setattr(anchor, "load", lambda: ledger)
    monkeypatch.setattr(anchor, "open_jobs", lambda all_jobs, status=None: {k: all_jobs[k] for k in open_ids if k in all_jobs})
    acts = keeper.rule_notice_pairs(_P(), cfg if cfg is not None else {"slug": "o/r"}, {}, {})
    return acts, recorded


def test_planted_disagreements_are_found_and_recorded(monkeypatch, tmp_path):
    rows = {"G19.9": "state: WAITING for the merge of pull request 7"}
    book = {"o/r": {"prs": {"7": {"state": "MERGED"}}}}
    ledger = {"job": {"t1": {"state": "done"}, "t2": {"state": "ordered"}}}
    acts, recorded = _run(monkeypatch, tmp_path, rows, book, ledger, ["t1", "t2"])
    # the two kinds are both present: a merged PR still waiting, and a closed job the anchor lists as open
    assert notice.ID_MERGED in recorded
    assert notice.ID_JOB in recorded
    assert {a["key"] for a in acts} == {notice.ID_MERGED, notice.ID_JOB}
    # a pair found is not a failed rule: the enforcement watcher stays quiet
    assert watch.failing_rules([json.dumps(a) for a in acts]) == {}


def test_no_disagreement_records_nothing(monkeypatch, tmp_path):
    rows = {"G19.9": "state: DONE"}
    book = {"o/r": {"prs": {"7": {"state": "MERGED"}}}}
    ledger = {"job": {"t2": {"state": "ordered"}}}
    acts, recorded = _run(monkeypatch, tmp_path, rows, book, ledger, ["t2"])
    assert recorded == [] and acts == []


def test_missing_slug_says_so_and_reads_nothing(monkeypatch, tmp_path):
    acts, recorded = _run(monkeypatch, tmp_path, {}, {}, {"job": {}}, [], cfg={})
    assert recorded == []
    assert acts and acts[0]["ok"] is False and "slug" in acts[0]["what"]
