"""P26: capture lasts up to one week; a lapsing capture asks the owner once, never extends itself."""
from datetime import datetime, timedelta, timezone

import pytest

from fieldkit.capture import switch

T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def test_one_week_is_the_manual_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(switch, "_write", lambda d: None)
    monkeypatch.setattr(switch, "edit_settings", lambda *a, **k: {})
    assert switch.MAX_MINUTES == 10080
    assert switch.turn_on("a lesson", 10080, home=tmp_path, now=T0)["until"].startswith("2026-12-08")
    with pytest.raises(ValueError):
        switch.turn_on("a lesson", 10081, home=tmp_path, now=T0)


def _state(hours_left):
    return {"on": True, "lesson": "x", "owner": "job-1", "until": (T0 + timedelta(hours=hours_left)).isoformat()}


def test_lapsing_capture_asks_the_owner_once(monkeypatch):
    d, items = _state(5), []
    monkeypatch.setattr(switch, "read", lambda: d)
    monkeypatch.setattr(switch, "_write", lambda x: d.update(x))
    monkeypatch.setattr(switch, "is_on", lambda *a, **k: True)
    add = lambda *a, **k: items.append((a, k))
    line = switch.ask_extension(now=T0, add=add)
    assert "never extend it yourself" in line and len(items) == 1
    assert items[0][1]["kind"] == "hardline"
    switch.ask_extension(now=T0, add=add)
    assert len(items) == 1


def test_capture_with_time_left_asks_nothing(monkeypatch):
    items = []
    monkeypatch.setattr(switch, "read", lambda: _state(100))
    monkeypatch.setattr(switch, "is_on", lambda *a, **k: True)
    assert switch.ask_extension(now=T0, add=lambda *a, **k: items.append(1)) == "" and not items


def test_a_failed_inbox_add_is_written_to_the_capture_ledger_not_lost(monkeypatch):
    d, logged = _state(5), []

    class Ledger:
        def log_error(self, where, exc, extra=None):
            logged.append((where, str(exc)))

    def broken(*a, **k):
        raise OSError("inbox is locked")

    monkeypatch.setattr(switch, "read", lambda: d)
    monkeypatch.setattr(switch, "_write", lambda x: d.update(x))
    monkeypatch.setattr(switch, "is_on", lambda *a, **k: True)
    monkeypatch.setattr(switch.st, "Store", Ledger)
    assert switch.ask_extension(now=T0, add=broken) == ""          # the hook still gets an empty line
    assert logged == [("switch.ask_extension", "inbox is locked")]
