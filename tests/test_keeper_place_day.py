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
    keeper.rule_place_day(P([{"row": f"G1.{n}"} for n in range(rows)]), {}, st, ctx)
    f = tmp_path / "state" / "gaps" / "rows" / "G11.45-places-low.md"
    assert f.is_file() is written
    assert st["place_days"] == [{"at": NOW, "pct": used, "rows": rows, "used": used, "offered": 100}]
    keeper.rule_place_day(P([{"row": f"G1.{n}"} for n in range(rows)]), {}, st, ctx)
    assert len(st["place_days"]) == 1


def _row(name):
    """An open row in the shape the keeper reads it from the plan: its name stands under `row`."""
    return {"row": name, "state": "OPEN", "what": "repair it", "repo": "", "line": ""}


@pytest.mark.parametrize("names,left", [([slotfill.PLACE_ROW], []), ([slotfill.ALARM_ROW, slotfill.PLACE_ROW, "G1.1"], ["G1.1"])])
def test_g11_45_no_alarm_counts_its_own_row_as_open_work(tmp_path, monkeypatch, names, left):
    """2027-01-02: the only open row was the one this count had written, so every day gave it a new paid job."""
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    monkeypatch.setattr(routing, "load", lambda: {"parallel": {"m": 4}})
    monkeypatch.setattr(routing, "choice", lambda d: {"mode": "m"})
    monkeypatch.setattr(routing, "running", lambda led: [])
    monkeypatch.setattr(keeper, "place_use", lambda led, now, cap, hours, live: (0, 100))
    rows, st = [_row(n) for n in names], {}
    assert [r["row"] for r in slotfill.startable_today(rows, NOW)] == names, "the real rows, not a made-up shape"
    keeper.rule_place_day(P(rows), {}, st, {"now": NOW, "led": {}})
    assert st["place_days"][0]["rows"] == len(left)
    assert (tmp_path / "state" / "gaps" / "rows" / f"{slotfill.PLACE_ROW}.md").exists() is bool(left)


def test_rows_that_wait_for_their_merge_ring_no_idle_alarm(monkeypatch):
    """Two repairs were sent and waited for the merge; the third row was the count's own, with every try used."""
    sent = slotfill.WAITS_MERGE
    rows = [_row("G11.45-a"), _row("G11.45-b"), _row(slotfill.PLACE_ROW)]
    st = {"slot_waits": {"G11.45-a": sent, "G11.45-b": sent}, "rows": {slotfill.PLACE_ROW: {"tries": slotfill.MAX_TRIES}}}
    slotfill.idle_reasons(P(rows), st, {"led": {}, "now": NOW})
    assert st["idle_counts"] == {sent: 2} and slotfill.only_outside(st["idle_counts"])
