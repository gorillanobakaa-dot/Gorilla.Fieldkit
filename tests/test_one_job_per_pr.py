"""One pull request, one repair job (2026-12-22: the keeper put a second job on PR 2290 while the first one was at work)."""
import pytest

from fieldkit.lifecycle import keeper, tasks

PR = {"number": 2290, "headRefOid": "d" * 40, "headRefName": "feat/x", "mergeable": "CONFLICTING"}


class Port:
    def parked(self, branch):
        return False


@pytest.fixture
def started(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(keeper, "_brief_dir", lambda: tmp_path)
    monkeypatch.setattr(keeper, "after_start", lambda p, ctx: None)
    monkeypatch.setattr(keeper, "_start", lambda p, rule, key, bp, what, ctx, **kw: got.append(what) or {"ok": True, "what": what})
    return got


def _pass(job, live, monkeypatch):
    monkeypatch.setattr(tasks, "is_live", lambda t, now, alive: live)
    st = {"done": {}}
    keeper._conflict_repairs(Port(), {}, st, {"led": {"T-1": {"id": "T-1", "status": "started", **job}}, "prs": [PR], "now": 0.0,
                                              "stamp": "now"})
    return st


@pytest.mark.parametrize("job", [{"title": "Rust wave 2: finish PR 2290"}, {"title": "x", "brief": "state/briefs/finish-pr2290.md"},
                                 {"title": "Repair PR #2290 (feat/x)"}])
def test_a_pr_with_a_live_job_gets_no_second_one_and_is_looked_at_again(started, monkeypatch, job):
    st = _pass(job, True, monkeypatch)
    assert started == [] and st["done"] == {}


@pytest.mark.parametrize("job,live", [({"title": "finish PR 2290"}, False), ({"title": "finish PR 22901"}, True),
                                      ({"title": "finish PR 229"}, True)])
def test_a_dead_job_or_another_pr_does_not_block_the_repair(started, monkeypatch, job, live):
    _pass(job, live, monkeypatch)
    assert len(started) == 1
