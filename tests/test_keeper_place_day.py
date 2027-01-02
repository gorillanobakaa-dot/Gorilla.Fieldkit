"""G19.240: once a day the share of used job places is kept; a low day with open rows writes one repair row."""
import pytest

from fieldkit.lifecycle import keeper, routing, slotfill

NOW = 2_000_000.0


class P:
    def __init__(self, rows):
        self.rows = rows

    def plan_rows(self):
        return self.rows


@pytest.mark.parametrize("used,rows,written", [(25, 3, True), (85, 3, False), (25, 0, False)])
def test_g19_240_a_low_day_with_open_rows_writes_one_repair_row(tmp_path, monkeypatch, used, rows, written):
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    monkeypatch.setattr(routing, "load", lambda: {"parallel": {"m": 4}})
    monkeypatch.setattr(routing, "choice", lambda d: {"mode": "m"})
    monkeypatch.setattr(routing, "running", lambda led: [])
    monkeypatch.setattr(keeper, "place_use", lambda led, now, cap, hours, live: (used, 100))
    monkeypatch.setattr(slotfill, "startable_today", lambda r, now: r)
    monkeypatch.setattr(slotfill, "idle_reasons", lambda p, st, ctx: "none")
    st, ctx = {}, {"now": NOW, "led": {}}
    keeper.rule_place_day(P(list(range(rows))), {}, st, ctx)
    f = tmp_path / "state" / "gaps" / "rows" / "G11.45-places-low.md"
    assert f.is_file() is written
    assert st["place_days"] == [{"at": NOW, "pct": used, "rows": rows, "used": used, "offered": 100}]
    keeper.rule_place_day(P(list(range(rows))), {}, st, ctx)
    assert len(st["place_days"]) == 1


def test_g11_45_the_alarms_own_row_is_no_open_work(tmp_path, monkeypatch):
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    monkeypatch.setattr(routing, "load", lambda: {"parallel": {"m": 4}})
    monkeypatch.setattr(routing, "choice", lambda d: {"mode": "m"})
    monkeypatch.setattr(routing, "running", lambda led: [])
    monkeypatch.setattr(keeper, "place_use", lambda led, now, cap, hours, live: (0, 100))
    monkeypatch.setattr(slotfill, "startable_today", lambda r, now: r)
    monkeypatch.setattr(slotfill, "idle_reasons", lambda p, st, ctx: "none")
    st = {}
    keeper.rule_place_day(P([{"id": keeper.PLACE_ROW, "state": "OPEN"}]), {}, st, {"now": NOW, "led": {}})
    assert st["place_days"][0]["rows"] == 0
    assert not (tmp_path / "state" / "gaps" / "rows" / "G11.45-places-low.md").exists()
