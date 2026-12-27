"""G19.268: the renewal of a mandate nothing else covers is asked once, inside the warning window."""
from datetime import date

from fieldkit.mandate import upkeep


def _paths(tmp_path, ends):
    p = tmp_path / "solo.yaml"
    p.write_text(f"ends: {ends}\n", encoding="utf-8")
    return [p]


def _patch(monkeypatch, ends):
    monkeypatch.setattr("fieldkit.mandate.mandate.verify", lambda p, today=None: (True, "ok"))
    monkeypatch.setattr(upkeep, "_ends", lambda p: ends)
    monkeypatch.setattr(upkeep, "_keepers", lambda p, paths, states, today: [])


def test_the_renewal_is_asked_once_inside_the_window(tmp_path, monkeypatch):
    ends = date(2026, 12, 30)
    _patch(monkeypatch, ends)
    calls, asked = [], {}

    def add(*a, **k):
        calls.append((a, k))
        return {"n": 7}

    paths = _paths(tmp_path, ends)
    first = upkeep.ask_renewal_once(asked, add, date(2026, 12, 25), paths)
    assert len(first) == 1 and len(calls) == 1                       # the case is there: one item
    assert upkeep.ask_renewal_once(asked, add, date(2026, 12, 26), paths) == [] and len(calls) == 1


def test_nothing_is_asked_outside_the_window_and_a_refused_add_is_asked_again(tmp_path, monkeypatch):
    ends = date(2026, 12, 30)
    _patch(monkeypatch, ends)
    paths = _paths(tmp_path, ends)
    asked = {}
    assert upkeep.ask_renewal_once(asked, lambda *a, **k: {"n": 1}, date(2026, 12, 1), paths) == []   # far ahead
    assert upkeep.ask_renewal_once(asked, lambda *a, **k: {"n": 0}, date(2026, 12, 25), paths) == [] and not asked
    assert len(upkeep.ask_renewal_once(asked, lambda *a, **k: {"n": 2}, date(2026, 12, 26), paths)) == 1


def test_a_covered_mandate_is_no_owner_step(tmp_path, monkeypatch):
    ends = date(2026, 12, 30)
    _patch(monkeypatch, ends)
    monkeypatch.setattr(upkeep, "_keepers", lambda p, paths, states, today: [(p, {}, date(2027, 2, 9))])
    assert upkeep.ask_renewal_once({}, lambda *a, **k: {"n": 1}, date(2026, 12, 26), _paths(tmp_path, ends)) == []
