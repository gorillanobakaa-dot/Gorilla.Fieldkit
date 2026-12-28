import contextlib

from fieldkit.lifecycle import keeper, slotfill


@contextlib.contextmanager
def _lock(now):
    yield True


def test_slot_look_runs_inside_a_round(monkeypatch):
    seen = []

    class P:
        def free_slots(self, led):
            return 1

        def ledger(self):
            return []

    monkeypatch.setattr(keeper, "lock", _lock)
    monkeypatch.setattr(keeper, "load_state", lambda: {})
    monkeypatch.setattr(keeper, "_retries", lambda st, now: None)
    monkeypatch.setattr(keeper, "refill", lambda p, cfg, st, ctx: seen.append(slotfill._ROUND is not None))
    keeper.slot_look(P(), {"hours": 1}, 1.0)
    assert seen == [True]
    assert slotfill._ROUND is None
