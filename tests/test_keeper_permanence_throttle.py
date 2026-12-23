"""G18.71: the permanence scan runs at most every every_min; between scans its last findings carry over."""
from types import SimpleNamespace

from fieldkit.lifecycle import keeper


def _finding(root="R", age=5.0):
    return {"kind": "UNPUSHED", "root": root, "branch": "b", "age_h": age, "detail": "d", "next": "n"}


def test_permanence_scan_runs_on_its_beat_and_carries_findings_between_scans(monkeypatch):
    from fieldkit.lifecycle import permanence
    monkeypatch.setattr(permanence, "stale", lambda findings, hours: findings)
    calls = []
    p = SimpleNamespace(permanence=lambda now: calls.append(now) or [_finding()])
    st = {}
    cfg = {"every_min": 30, "stale_after_h": 2}
    ctx = {"now": 10_000, "wake": []}
    keeper.rule_permanence(p, cfg, st, ctx)
    assert len(calls) == 1 and [w["key"] for w in ctx["wake"]] == ["stale:unpushed:R:b"]
    for now in (10_300, 10_900):  # 5 and 15 minutes later: no scan, the finding is still offered to the wake state
        ctx = {"now": now, "wake": []}
        keeper.rule_permanence(p, cfg, st, ctx)
        assert [w["key"] for w in ctx["wake"]] == ["stale:unpushed:R:b"]
    assert len(calls) == 1
    ctx = {"now": 10_000 + 30 * 60, "wake": []}
    keeper.rule_permanence(p, cfg, st, ctx)
    assert len(calls) == 2


def test_the_yaml_sets_the_permanence_beat():
    assert float(keeper.load()["rules"]["permanence"]["every_min"]) == 30
