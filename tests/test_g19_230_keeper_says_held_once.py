from types import SimpleNamespace

from fieldkit.github import ghcore, why
from fieldkit.lifecycle import keeper


class _GH:
    def json(self, *a):
        return {"workflow_runs": [{"id": 5}]}, ""


def test_g19_230_keeper_says_a_held_job_once(monkeypatch):
    monkeypatch.setattr(ghcore, "reader", lambda: _GH())

    def held(gh, slug, rid, seen, root=".", now=None):
        return why._once((rid, "j"), "HELD shard 6", seen)
    monkeypatch.setattr(why, "held_in_run", held)
    p, st = SimpleNamespace(repo=".", slug="o/r"), {}
    first = keeper.rule_held_ci(p, {}, st, {"now": 1.0})
    assert [a["what"] for a in first] == ["HELD shard 6"]
    assert keeper.rule_held_ci(p, {}, st, {"now": 2.0}) == []
    assert "held_ci" in keeper.RULES
