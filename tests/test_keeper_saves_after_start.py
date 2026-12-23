"""G17.94: a pass cut off after a start still remembers it. G17.95: fk queue says each brief's state."""
import pytest

from fieldkit.lifecycle import keeper, slotfill


def test_a_start_is_saved_before_the_pass_ends(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "is_open", lambda *a: False)
    monkeypatch.setattr(keeper, "slots_alarm", lambda *a: None)

    def starter(p, rc, st, ctx):
        st["queue"]["queue:b.md"] = "stamp"
        return [keeper._act("x", "k", "started job T-1")]

    def cutoff(p, rc, st, ctx):
        raise KeyboardInterrupt

    monkeypatch.setattr(keeper, "RULES", {"starter": starter, "cut": cutoff})

    class P:
        repo = str(tmp_path)

        def __getattr__(self, n):
            return lambda *a, **k: []

        def ledger(self):
            return {}
    cfg = {"every_min": 5, "hours": 24, "rules": {"starter": {"enabled": True}, "cut": {"enabled": True}}}
    with pytest.raises(KeyboardInterrupt):
        keeper.tick(P(), cfg)
    assert keeper.load_state()["queue"].get("queue:b.md") == "stamp"


def test_queue_line_states():
    led = {"a": {"id": "T-9", "brief": "x/b.md", "status": "started"}}
    q = {"queue:x/b.md": "s", "queue:r.md": "refused no row"}
    assert slotfill.queue_state_of("c.md", q, led) == "waits"
    assert slotfill.queue_state_of("x/b.md", q, led) == "started T-9"
    assert slotfill.queue_state_of("r.md", q, led) == "refused no row"
