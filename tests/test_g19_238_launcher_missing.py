from fieldkit.autopilot import inbox
from fieldkit.core import launcher_guard
from fieldkit.lifecycle import keeper


def test_missing_launcher_is_said_once(monkeypatch):
    added = []
    monkeypatch.setattr(inbox, "add", lambda *a, **k: added.append(a))
    monkeypatch.setattr(launcher_guard, "held_problems", lambda: ["FAIL fk.exe is missing and fk.exe.held lies beside it. Fix: cp a b"])
    st = {}
    assert len(keeper.rule_launcher_missing(None, {}, st, {"now": 1})) == 1
    assert keeper.rule_launcher_missing(None, {}, st, {"now": 2}) == []
    assert len(added) == 1
    monkeypatch.setattr(launcher_guard, "held_problems", lambda: [])
    assert keeper.rule_launcher_missing(None, {}, st, {"now": 3}) == [] and len(added) == 1
