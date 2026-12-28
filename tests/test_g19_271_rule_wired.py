from types import SimpleNamespace

from fieldkit.lifecycle import keeper
from fieldkit.method import batch, ci_wake


def test_g19_271_the_daily_rule_writes_one_finding_per_orphan(monkeypatch):
    found = []
    monkeypatch.setattr(batch, "_status_gh", lambda repo: None)
    monkeypatch.setattr(ci_wake, "orphans", lambda now=None, state_fn=None: [(7, "CI ended for pull request 7")])
    monkeypatch.setattr(ci_wake, "report", lambda items, add=None: found.extend(items) or len(items))
    p = SimpleNamespace(repo=".")
    st = {}
    acts = keeper.rule_ci_orphans(p, {}, st, {"now": 1_000_000.0})
    assert found == [(7, "CI ended for pull request 7")] and len(acts) == 1
    assert keeper.rule_ci_orphans(p, {}, st, {"now": 1_000_100.0}) == []   # once a day
