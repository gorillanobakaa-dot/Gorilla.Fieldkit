"""An ordered job starts at the head of a keeper pass, and the pass says which rule is slow (2026-12-22: 18 minutes with
free slots, because the start rule stood 20th and nothing measured the time spent waiting on git and gh)."""
import time

from fieldkit.lifecycle import keeper


def test_a_red_main_then_the_ordered_jobs_come_first():
    assert list(keeper.RULES)[:2] == ["main_red", "waiting_start"]
    assert list(keeper.RULES)[-1] == "wake"


def test_a_rule_that_waits_is_named_with_its_seconds(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    clock = {"t": 0.0}

    class Ports:
        repo = str(tmp_path)

        def __getattr__(self, name):
            return lambda *a, **k: []

        def ledger(self):
            return {}

    def slow(p, rc, st, ctx):
        clock["t"] += clock["step"]
        return []
    monkeypatch.setattr(keeper, "slots_alarm", lambda *a: None)
    monkeypatch.setattr(keeper, "is_open", lambda *a: False)
    monkeypatch.setattr(time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(keeper, "RULES", {"slow": slow, "quick": lambda *a: []})
    cfg = {"every_min": 5, "hours": 24, "rules": {"slow": {"enabled": True}, "quick": {"enabled": True}}}
    clock["step"] = 700
    keeper.tick(Ports(), cfg)
    assert keeper.load_state()["slow_walls"] == {"slow": 700}
    clock["step"] = 1
    keeper.tick(Ports(), cfg)
    assert keeper.load_state()["slow_walls"] == {}                     # fast again: the note goes
