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


def test_eighty_rows_ask_github_once_not_eighty_times():
    """G19.503 done-when: a round over 80 rows asks for the pull request states once, never one `gh pr view` per row."""
    calls = {"list": 0, "one": 0}

    class P:
        def pr_states(self):
            calls["list"] += 1
            return {n: "OPEN" for n in range(1, 81)}

        def pr_merged(self, n):
            calls["one"] += 1
            return {"state": "OPEN"}

    slotfill.round_begin()
    try:
        got = [slotfill.pr_state(P(), n) for n in range(1, 81)] + [slotfill.pr_waits(P(), n) for n in range(1, 81)]
    finally:
        slotfill.round_end()
    assert got[:80] == ["OPEN"] * 80 and all(got[80:])
    assert calls == {"list": 1, "one": 0}


def test_eighty_rows_start_under_a_hundred_programs_with_the_real_ports(monkeypatch):
    """G19.503 done-when: the real Ports over 80 open rows starts fewer than 100 programs (here: gh calls) in one round."""
    started = []

    class G:
        slug = "o/r"

        def _json(self, *args, **kw):
            started.append(args)
            return {}

    ports = keeper.Ports()
    monkeypatch.setattr(ports, "newest_prs", lambda: [{"number": n, "state": "OPEN"} for n in range(1, 81)], raising=False)
    monkeypatch.setattr(ports, "gh", lambda: G(), raising=False)
    slotfill.round_begin()
    try:
        got = [slotfill.pr_state(ports, n) for n in range(1, 81)] + [slotfill.pr_waits(ports, n) for n in range(1, 81)]
    finally:
        slotfill.round_end()
    assert len(got) == 160 and got[:80] == ["OPEN"] * 80   # the case was there: 160 questions asked
    assert len(started) < 100
    assert started == []                                      # the list answered them all: no `gh pr view` at all


def test_the_plan_look_asks_each_question_once_and_drops_the_answers_after(monkeypatch):
    """2026-12-30: this look kept nothing: 15 of its 19 programs asked git the same thing again, 16 looks in 3 hours."""
    asked = []

    class P:
        def ledger(self):
            return {}

    monkeypatch.setattr(keeper, "lock", _lock)
    monkeypatch.setattr(keeper, "load_state", lambda: {})
    monkeypatch.setattr(slotfill, "_row_gone", lambda repo, path: False)
    monkeypatch.setattr(slotfill, "_git_main_text", lambda repo, path: asked.append(path) or "text")

    def rule(p, rc, st, ctx):
        assert [slotfill.git_main_text("r", "a.md") for _ in range(5)] == ["text"] * 5
        if len(asked) > 1:
            raise RuntimeError("a rule that fails")
        return []

    monkeypatch.setattr(keeper, "rule_plan_flip", rule)
    cfg = {"rules": {"plan_flip": {"enabled": True}}}
    assert keeper.flip_look(P(), cfg, 1.0) == []
    assert asked == ["a.md"]
    with contextlib.suppress(RuntimeError):
        keeper.flip_look(P(), cfg, 2.0)
    assert asked == ["a.md"] * 2, "the next look asks again: main may have moved"
    assert slotfill._ROUND is None, "also after an error"
