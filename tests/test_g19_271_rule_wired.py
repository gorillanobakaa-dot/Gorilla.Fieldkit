from types import SimpleNamespace

import pytest

from fieldkit.lifecycle import keeper
from fieldkit.method import batch, ci_wake


def test_g19_271_the_daily_rule_writes_one_finding_per_orphan(monkeypatch):
    found, asked = [], {}
    monkeypatch.setattr(batch, "_status_gh", lambda repo: pytest.fail("asked GitHub: the round's list answers"))

    def orphans(now=None, state_fn=None):
        asked.update({n: state_fn(n) for n in (7, 8)})
        return [(7, "CI ended for pull request 7")]
    monkeypatch.setattr(ci_wake, "orphans", orphans)
    monkeypatch.setattr(ci_wake, "report", lambda items, add=None: found.extend(items) or len(items))
    p = SimpleNamespace(repo=".")
    st = {}
    acts = keeper.rule_ci_orphans(p, {}, st, {"now": 1_000_000.0, "prs": [{"number": 7}]})
    assert found == [(7, "CI ended for pull request 7")] and len(acts) == 1
    assert asked == {7: "OPEN", 8: "ENDED"}
    assert keeper.rule_ci_orphans(p, {}, st, {"now": 1_000_100.0}) == []   # once a day
