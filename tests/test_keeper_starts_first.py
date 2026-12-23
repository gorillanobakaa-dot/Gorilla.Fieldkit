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


class _Ports:
    """A keeper with nothing to do but what one test gives it."""

    def __init__(self, repo, prs=(), free=0):
        self.repo, self._prs, self.free, self.asked = str(repo), list(prs), free, []

    def __getattr__(self, name):
        return lambda *a, **k: []

    def ledger(self):
        return {}

    def prs(self):
        return self._prs

    def free_slots(self, led):
        return self.free


def _setup(tmp_path, monkeypatch, rules):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "is_open", lambda *a: False)
    monkeypatch.setattr(keeper, "RULES", rules)
    return {"every_min": 5, "hours": 24, "rules": {n: {"enabled": True} for n in rules}}


def test_ordered_jobs_start_before_the_ci_of_every_pr_is_read(tmp_path, monkeypatch):
    order = []
    rules = {n: (lambda *a, _n=n: order.append(_n) or []) for n in ("main_red", "waiting_start", "later")}
    cfg = _setup(tmp_path, monkeypatch, rules)
    p = _Ports(tmp_path, [{"headRefOid": f"s{i}", "headRefName": "fix/x", "number": i} for i in range(3)])
    p.ci_state = lambda sha: order.append("ci") or ("green", "")
    monkeypatch.setattr(keeper, "slots_alarm", lambda *a: order.append("alarm"))
    keeper.tick(p, cfg)
    assert order == ["main_red", "waiting_start", "ci", "ci", "ci", "alarm", "later"]


def test_the_ci_of_the_prs_is_read_a_few_at_a_time_and_one_bad_read_hides_nothing():
    import threading
    both = threading.Barrier(2, timeout=20)
    prs = [{"headRefOid": s, "headRefName": "fix/x"} for s in ("a", "b", "a")]
    prs += [{"headRefOid": "draft", "headRefName": "fix/x", "isDraft": True}, {"headRefOid": "other", "headRefName": "someone/x"}]

    def ask(sha):
        both.wait()                                                    # passes only when two reads run at once
        if sha == "b":
            raise RuntimeError("gh is away")
        return "green", ""
    cache = {}
    old, keeper.os.cpu_count = keeper.os.cpu_count, lambda: 2
    try:
        keeper.read_ci(cache, prs, ask)
    finally:
        keeper.os.cpu_count = old
    assert cache == {"a": ("green", ""), "b": ("none", "gh is away")}


def test_a_place_that_comes_free_in_a_long_pass_is_taken_in_that_pass(tmp_path, monkeypatch):
    from fieldkit.lifecycle import waiting
    clock, starts = {"t": 0.0}, []

    def slow(p, rc, st, ctx):
        clock["t"] += 61
        return []

    def quick(p, rc, st, ctx):
        clock["t"] += 1
        return []
    rules = {"waiting_start": lambda *a: [], "slow": slow, "quick": quick, "quick2": quick}
    cfg = _setup(tmp_path, monkeypatch, rules)
    monkeypatch.setattr(keeper, "slots_alarm", lambda *a: None)
    monkeypatch.setattr(time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(waiting, "items", lambda: [{"key": "k"}])
    monkeypatch.setattr(keeper, "rule_waiting_start", lambda *a: starts.append(clock["t"]) or [])
    keeper.tick(_Ports(tmp_path, free=1), cfg)
    assert starts == [0.0, 61.0]                                       # at once, before the slow rule; then once after it, not after each quick one
    starts.clear()
    keeper.tick(_Ports(tmp_path, free=0), cfg)
    assert starts == []                                                # no free place: nothing is tried
    monkeypatch.setattr(waiting, "items", lambda: [])
    keeper.tick(_Ports(tmp_path, free=1), cfg)
    assert starts == []


def test_an_open_pr_is_known_from_the_list_and_an_ended_one_is_asked_once():
    """2026-12-23: a pass asked GitHub 669 questions in 26 minutes, the same ones at every look for a free place."""
    from fieldkit.lifecycle import slotfill
    asked, state = [], {8: "MERGED", 9: "CLOSED", 10: "OPEN"}

    class G:
        slug = "o/r"

        def _json(self, what, verb, *a):
            asked.append(a[0] if verb == "view" else verb)
            return [{"number": 7, "headRefOid": "h"}] if verb == "list" else {"state": state[int(a[0])]}
    p = keeper.Ports.__new__(keeper.Ports)
    p._gh = G()
    p.prs()
    for _ in range(3):
        assert [slotfill.pr_waits(p, n) for n in (7, 8, 9)] == [True, True, False]
    assert asked == ["list", "8", "9"]
    assert slotfill.pr_waits(p, 10) and slotfill.pr_waits(p, 10)       # opened after the list: asked until it ends
    assert asked[3:] == ["10", "10"]
