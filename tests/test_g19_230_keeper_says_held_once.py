from types import SimpleNamespace

from fieldkit.github import ghcore, why
from fieldkit.lifecycle import keeper


CTX = {"now": 1.0, "prs": [{"statusCheckRollup": [{"status": "IN_PROGRESS"}]}]}


class _GH:
    def json(self, *a):
        return {"workflow_runs": [{"id": 5}]}, ""


def test_g19_230_keeper_says_a_held_job_once(monkeypatch):
    monkeypatch.setattr(ghcore, "reader", lambda: _GH())

    def held(gh, slug, rid, seen, root=".", now=None):
        return why._once((rid, "j"), "HELD shard 6", seen)
    monkeypatch.setattr(why, "held_in_run", held)
    p, st = SimpleNamespace(repo=".", slug="o/r"), {}
    first = keeper.rule_held_ci(p, {}, st, CTX)
    assert [a["what"] for a in first] == ["HELD shard 6"]
    assert keeper.rule_held_ci(p, {}, st, {**CTX, "now": 2.0}) == []
    assert "held_ci" in keeper.RULES


def test_g19_230_no_unfinished_check_asks_github_nothing(monkeypatch):
    monkeypatch.setattr(ghcore, "reader", lambda: (_ for _ in ()).throw(AssertionError("GitHub was asked")))
    quiet = {"now": 1.0, "prs": [{"statusCheckRollup": [{"status": "COMPLETED"}]}]}
    assert keeper.rule_held_ci(SimpleNamespace(repo=".", slug="o/r"), {}, {}, quiet) == []
