"""A batch that closes in the middle of a keeper pass is followed by the next one in that pass (2026-12-23: 69 green pull
requests waited for a pass of 34 minutes to end)."""
from test_keeper_refill_rows import _Ports, _setup

from fieldkit.lifecycle import keeper

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

OLD, NOW = [{"number": 1, "isDraft": True}], [{"number": 2, "isDraft": True}]


def _run(tmp_path, monkeypatch, prs, **rule):
    cfg, _ = _setup(tmp_path, monkeypatch)
    seen, lists = [], iter(prs)
    ports = _Ports(tmp_path, free=0)
    ports.prs = lambda: next(lists)
    keeper.RULES["batch_join"] = lambda p, rc, st, ctx: seen.append(ctx["prs"]) or []
    cfg["rules"]["batch_join"] = dict({"enabled": True, "run": True}, **rule)
    return keeper.tick(ports, cfg), seen


def test_the_batch_rule_looks_again_after_a_slow_rule_with_a_fresh_list(tmp_path, monkeypatch):
    _, seen = _run(tmp_path, monkeypatch, [OLD, NOW])
    assert seen == [NOW, OLD], "after the slow rule with the list of now; then at its own place in the pass"


def test_a_first_read_that_failed_does_not_end_the_looks_of_the_pass(tmp_path, monkeypatch):
    cfg, _ = _setup(tmp_path, monkeypatch)
    seen, reads, ports = [], [], _Ports(tmp_path, free=0)

    def prs():
        reads.append(1)
        if len(reads) == 1:
            raise RuntimeError("gh down")
        return NOW
    ports.prs = prs
    keeper.RULES["batch_join"] = lambda p, rc, st, ctx: seen.append(ctx["prs"]) or []
    cfg["rules"]["batch_join"] = {"enabled": True, "run": True}
    keeper.tick(ports, cfg)
    assert seen == [NOW, []], "an unreadable list is not an empty one: the look asks GitHub again"


def test_a_batch_rule_switched_off_stays_off_between_the_rules(tmp_path, monkeypatch):
    _, seen = _run(tmp_path, monkeypatch, [OLD, NOW], enabled=False)
    assert seen == []


def test_a_batch_rule_that_only_watches_starts_nothing_between_the_rules(tmp_path, monkeypatch):
    _, seen = _run(tmp_path, monkeypatch, [OLD, NOW], run=False)
    assert seen == [OLD]


def test_github_silent_between_the_rules_never_stops_the_pass(tmp_path, monkeypatch):
    r, seen = _run(tmp_path, monkeypatch, [OLD])                  # the second read raises
    assert seen == [OLD]
    assert any(a["rule"] == "batch_join" and "looking for a batch failed" in a["what"] for a in r["actions"])
