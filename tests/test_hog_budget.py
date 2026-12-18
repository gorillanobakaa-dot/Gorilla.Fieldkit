"""G11.38: every hook and loop has a budget in fieldkit/hog/budget.yaml, and the gate can fail."""
import sys

import pytest

from fieldkit.hog import budget


def test_budget_file_is_well_formed():
    d = budget.load()
    assert set(d["kinds"]) >= {"hook", "listener", "loop"}
    ids = [i["id"] for i in d["items"]]
    assert len(ids) == len(set(ids))
    assert all(i["kind"] in d["kinds"] for i in d["items"])
    assert d["kinds"]["listener"]["base_mb"] <= 50 and d["total_background_mb"] <= 300


def test_limits_scale_down_with_ram():
    assert budget.limit_mb("listener", ram_gb=64) == 50
    assert budget.limit_mb("listener", ram_gb=2) == 25
    assert budget.limit_mb("listener", ram_gb=0.01) == budget.load()["floor_mb"]


def test_gate_fails_when_over_and_on_second_copy():
    it = {"id": "x", "kind": "listener"}
    assert budget.check_item(it, 10, copies=1, ram_gb=4) == []
    assert any("over budget" in p for p in budget.check_item(it, 570, ram_gb=4))      # the 570 MB ear
    assert any("copies" in p for p in budget.check_item(it, 10, copies=2, ram_gb=4))  # the 85 ears
    assert any("takes" in p for p in budget.check_item({"id": "h", "kind": "hook"}, 5, secs=3.0, ram_gb=4))


def test_undeclared_item_is_refused():
    assert budget.undeclared(["room-hook", "brand-new-loop"]) == ["brand-new-loop"]


def test_mutation_loosened_budget_is_caught():
    d = budget.load()
    d["kinds"]["listener"]["base_mb"] = 100000
    # the loosened copy lets 570 MB through; the real file must not
    assert budget.check_item({"id": "ear", "kind": "listener"}, 570, ram_gb=4, data=d) == []
    assert budget.check_item({"id": "ear", "kind": "listener"}, 570, ram_gb=4) != []


@pytest.mark.parametrize("item", ["trim-hook", "anchor-hook"])
def test_cheap_hooks_stay_within_budget(item):
    d = budget.load()
    it = next(i for i in d["items"] if i["id"] == item)
    mb, _ = budget.measure([sys.executable, *it["run"]])
    assert budget.check_item(it, mb, None, data=d) == []
