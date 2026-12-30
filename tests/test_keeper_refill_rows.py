"""A place that comes free in the middle of a keeper pass is filled from the queue and the plan in that pass, and the
"slots empty" alarm counts from the newest start (2026-12-23, 08:30-10:30: a job lasted 6.5 minutes, a place was filled
from the plan once per pass, about every 15 minutes: 286 of 480 place-minutes were used, and the alarm said "SLOTS
EMPTY 60 min: 4 free slots" in an hour in which 15 jobs had started)."""
import time

from fieldkit.lifecycle import keeper

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")


class _Ports:
    def __init__(self, repo, free=1):
        self.repo, self.free = str(repo), free

    def __getattr__(self, name):
        return lambda *a, **k: []

    def ledger(self):
        return {}

    def free_slots(self, led):
        return self.free


def _setup(tmp_path, monkeypatch, wake=lambda: []):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    clock, ran = {"t": 0.0}, []

    def slow(p, rc, st, ctx):
        clock["t"] += 61                                               # one slow rule: the pass looks for a free place after it
        ran.append("slow")
        return []

    def starter(name):
        return lambda p, rc, st, ctx: ran.append(name) or []
    rules = {"waiting_start": lambda *a: [], "slow": slow, "died_restart": starter("died_restart"),
             "queue_start": starter("queue_start"), "slot_fill": starter("slot_fill"), "wake": lambda *a: wake()}
    from fieldkit.lifecycle import waiting
    monkeypatch.setattr(waiting, "items", lambda: [])                  # no job `task start` saved: only the other starters
    monkeypatch.setattr(keeper, "slots_alarm", lambda *a: None)
    monkeypatch.setattr(keeper, "is_open", lambda *a: False)
    monkeypatch.setattr(time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(keeper, "RULES", rules)
    return {"every_min": 5, "hours": 24, "rules": {n: {"enabled": True} for n in rules}}, ran


STARTERS = ["died_restart", "queue_start", "slot_fill"]


def test_g17_93_a_free_place_is_filled_from_the_queue_and_the_plan_inside_the_pass(tmp_path, monkeypatch):
    cfg, ran = _setup(tmp_path, monkeypatch)
    keeper.tick(_Ports(tmp_path, free=1), cfg)
    assert ran == STARTERS + ["slow"] + STARTERS + STARTERS, "at the first look, before the slow rule (G18.102); at the look after it; at their own place in the pass"


def test_g17_93_a_full_computer_is_asked_for_nothing_more(tmp_path, monkeypatch):
    cfg, ran = _setup(tmp_path, monkeypatch)
    keeper.tick(_Ports(tmp_path, free=0), cfg)
    assert ran == ["slow"] + STARTERS


def test_g17_93_a_starter_that_is_switched_off_stays_off_at_the_look(tmp_path, monkeypatch):
    cfg, ran = _setup(tmp_path, monkeypatch)
    cfg["rules"]["slot_fill"]["enabled"] = False
    keeper.tick(_Ports(tmp_path, free=1), cfg)
    assert ran == ["died_restart", "queue_start", "slow", "died_restart", "queue_start", "died_restart", "queue_start"]


def test_g17_93_a_repair_that_found_no_place_keeps_its_turn_until_one_started(tmp_path, monkeypatch):
    refused = [keeper._act("red_fix", "red-unproven:1:abc", "woke a headless sonnet job for red-unproven:1:abc: no free slot (4 run)", False)]
    cfg, ran = _setup(tmp_path, monkeypatch, wake=lambda: list(refused))
    keeper.tick(_Ports(tmp_path, free=1), cfg, now=1000.0)             # this pass: the repair is told "no free slot"
    assert keeper.load_state()["repair_waits"] is True
    st = keeper.load_state()
    st["own"] = {"T1": {"rule": "slot_fill", "key": "row:G1:1", "at": 1000.0}}   # the newest start was a plan row
    keeper.save_state(st)
    ran.clear()
    keeper.tick(_Ports(tmp_path, free=1), cfg, now=2000.0)
    assert ran == ["slow"] + STARTERS, "the place that came free is left for the repair: nothing started at the look"
    st = keeper.load_state()
    st["own"]["T2"] = {"rule": "red_fix", "key": "red-unproven:1:abc", "at": 2000.0}   # the repair got its place
    keeper.save_state(st)
    ran.clear()
    keeper.tick(_Ports(tmp_path, free=1), cfg, now=3000.0)
    assert ran == STARTERS + ["slow"] + STARTERS + STARTERS, "after the repair started, a free place goes to the queue and the plan again"
    refused.clear()
    keeper.tick(_Ports(tmp_path, free=1), cfg, now=4000.0)
    assert keeper.load_state()["repair_waits"] is False, "no repair was refused in this pass: nobody is waited for"


def test_g19_456_a_waiting_repair_keeps_one_place_and_the_plan_gets_the_others(tmp_path, monkeypatch):
    refused = [keeper._act("red_fix", "red-unproven:1:abc", "woke a headless sonnet job for red-unproven:1:abc: no free slot (4 run)", False)]
    cfg, ran = _setup(tmp_path, monkeypatch, wake=lambda: list(refused))
    keeper.tick(_Ports(tmp_path, free=1), cfg, now=1000.0)             # this pass: the repair is told "no free slot"
    st = keeper.load_state()
    st["own"] = {"T1": {"rule": "slot_fill", "key": "row:G1:1", "at": 1000.0}}   # the newest start was a plan row
    keeper.save_state(st)
    ran.clear()
    keeper.tick(_Ports(tmp_path, free=7), cfg, now=2000.0)             # 2026-12-27 17:00: seven of eight places stood free
    assert ran == STARTERS + ["slow"] + STARTERS + STARTERS, "seven free places: the plan and the queue start jobs at every look"


HOLDS = [({"repair_waits": waits, "own": {"T1": {"rule": rule, "key": "k", "at": 1000.0}}}, free)
         for waits in (True, False) for rule in ("slot_fill", "queue_start", "red_fix", "wake", "died_restart")
         for free in (2, 3, 8)]


@_pytest_lp.mark.parametrize("state,free", HOLDS)
def test_two_free_places_and_work_start_a_job_whatever_the_keeper_remembers(tmp_path, monkeypatch, state, free):
    """The class, not the case (owner 2026-12-27): no remembered state leaves two or more places to nobody."""
    cfg, ran = _setup(tmp_path, monkeypatch)
    st = keeper.load_state()
    st.update(state)
    keeper.save_state(st)
    ctx = {"led": {}, "actions": [], "own": st["own"], "now": 2000.0}
    keeper.refill(_Ports(tmp_path, free=free), cfg, st, ctx)
    assert sorted(ran) == sorted(STARTERS), f"{free} free places, state {state}: the queue and the plan were not asked"


def test_a_place_kept_for_a_repair_says_so_in_the_status_line(tmp_path, monkeypatch):
    cfg, ran = _setup(tmp_path, monkeypatch)
    st = keeper.load_state()
    st.update({"repair_waits": True, "own": {"T1": {"rule": "slot_fill", "key": "k", "at": 1000.0}},
               "slots_next": "slot_fill starts row G1 next"})
    keeper.refill(_Ports(tmp_path, free=1), cfg, st, {"led": {}, "actions": [], "own": st["own"], "now": 2000.0})
    assert ran == [] and st["slots_next"] == keeper.KEPT_FOR_REPAIR, "one place, a repair waits: kept, and said"


class _Pool:
    """Two free places and one red pull request: work exists."""

    def free_slots(self, led):
        return 2


def _alarm(tmp_path, monkeypatch, since, newest_start, now=1_800_000_000.0, said=""):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    st = {"slots_empty_since": now - since, "slots_next": said}
    led = {"T1": {"at": keeper._stamp(now - newest_start)}} if newest_start is not None else {}
    ctx = {"led": led, "now": now, "wake": [], "prs": [{"headRefName": "fix/x", "headRefOid": "s1"}], "ci": lambda sha: ("red", "")}
    keeper.slots_alarm(_Pool(), {}, st, ctx)
    return keeper.slots_alarm_text(), ctx["wake"]


def test_g17_93_the_alarm_counts_from_the_newest_start_not_from_the_first_free_place_seen(tmp_path, monkeypatch):
    text, wake = _alarm(tmp_path, monkeypatch, since=3600, newest_start=120)
    assert text == "" and wake == [], "a job started two minutes ago: the pool is working, no alarm"
    text, wake = _alarm(tmp_path, monkeypatch, since=3600, newest_start=900)
    assert "SLOTS EMPTY: no job started for 15 min: 2 free slot(s)" in text and wake[0]["key"] == "slots-empty"


def test_g19_231_the_alarm_never_promises_a_start_when_no_row_can_start(tmp_path, monkeypatch):
    text, _wake = _alarm(tmp_path, monkeypatch, since=3600, newest_start=900)
    assert "the keeper starts them this tick" in text, "slot filling did not say it is stuck: the keeper does start them"
    stuck = "cannot start a row: all 17 open row(s) wait: 8 blocked, 5 closed"
    text, wake = _alarm(tmp_path, monkeypatch, since=3600, newest_start=900, said=stuck)
    assert "the keeper starts them this tick" not in text, "2026-12-27: that promise was read as 'handled' for four hours"
    assert "NO ROW CAN START" in text and "8 blocked, 5 closed" in text and "fk queue retry" in text
    assert wake[0]["key"] == "slots-empty"


def test_g19_526_no_alarm_when_every_open_row_waits_for_somebody_else(tmp_path, monkeypatch):
    from fieldkit.lifecycle import slotfill
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    monkeypatch.setattr(slotfill, "startable", lambda rows: rows)
    pool = _Pool()
    pool.plan_rows = lambda: [{"row": "G1"}, {"row": "G2"}]

    def look(counts, said="slot_fill cannot start a row: all 2 open row(s) wait", red=False):
        monkeypatch.setattr(slotfill, "idle_reasons", lambda p, st, ctx: st.update(idle_counts=counts) or "words")
        now = 1_800_000_000.0
        ctx = {"led": {}, "now": now, "wake": [], "ci": lambda sha: ("red" if red else "green", ""),
               "prs": [{"headRefName": "fix/x", "headRefOid": "s1"}]}
        keeper.slots_alarm(pool, {}, {"slots_empty_since": now - 3600, "slots_next": said}, ctx)
        return keeper.slots_alarm_text()
    outside = {slotfill.OUTSIDE_DOORS[0]: 2}
    assert "SLOTS EMPTY" in look({slotfill.OUTSIDE_DOORS[0]: 1, "closed: plan_flip": 1}), "one row could be freed: said"
    assert look(outside) == "", "nothing here can start: no alarm, and the old one is gone"
    assert "SLOTS EMPTY" in look(outside, red=True), "a red change is work"
    assert "SLOTS EMPTY" in look(outside, said="slot_fill starts row G1 next"), "a row that starts is work"
    # 2026-12-30: "2 open row(s) ... no open row in the plan": both were built and waited for the merge
    assert look({}, said="no open row in the plan: nothing to start") == "", "the starter found nothing to start: no alarm"
    assert "SLOTS EMPTY" in look({}, said="no open row in the plan: nothing to start", red=True), "a red change is work"


def test_g19_244_every_alarm_line_agrees_with_the_starter(tmp_path, monkeypatch):
    for said in ("cannot start now: too hot", "no open row in the plan: nothing to start"):
        text, _wake = _alarm(tmp_path, monkeypatch, since=3600, newest_start=900, said=said)
        assert "the keeper starts them this tick" not in text, said
        assert said in text, said
    stuck = "slot_fill cannot start a row: all 2 open row(s) wait (closed, refused, tries used or running)"
    text, _wake = _alarm(tmp_path, monkeypatch, since=3600, newest_start=900, said=stuck)
    assert "Nothing here starts by itself" not in text, "one red pull request: the red repair rule may still start"
    assert "No plan row starts by itself" in text


def test_g17_93_with_no_start_at_all_the_alarm_counts_from_the_first_free_place_seen(tmp_path, monkeypatch):
    text, _wake = _alarm(tmp_path, monkeypatch, since=3600, newest_start=None)
    assert "no job started for 60 min" in text
    text, _wake = _alarm(tmp_path, monkeypatch, since=3600, newest_start=7200)
    assert "no job started for 60 min" in text, "an older start changes nothing"


def test_g19_456_dry_slot_fill_starts_nothing(monkeypatch):
    """A dry look of the slot-fill rule calls no start."""
    from fieldkit.lifecycle import slotfill
    monkeypatch.setattr(slotfill, "rule_slot_fill", lambda *a: (_ for _ in ()).throw(AssertionError("started")))
    out = keeper.rule_slot_fill(None, {}, {}, {"dry": True})
    assert out and out[0]["key"] == "dry"


def test_g19_462_a_look_that_used_its_cpu_allowance_starts_no_more_jobs(tmp_path, monkeypatch):
    """Step 4: starting a job costs ~30 CPU-s (46-86 programs); a look stops starting when it spent its allowance."""
    from fieldkit.hog import registry
    cfg, ran = _setup(tmp_path, monkeypatch)
    spent = {"s": 0.0}

    def start(name):
        def rule(p, rc, st, ctx):
            ran.append(name)
            spent["s"] += 40.0
            return [keeper._act(name, "k", "task T-1 started", True)]
        return rule
    for n in STARTERS:
        keeper.RULES[n] = start(n)
    monkeypatch.setattr(registry, "spent_s", lambda: spent["s"])
    st = keeper.load_state()
    ctx = {"led": {}, "actions": [], "own": st["own"], "now": 2000.0, "cost_stop_s": 50.0}
    keeper.refill(_Ports(tmp_path, free=5), cfg, st, ctx)
    assert ran == ["died_restart", "queue_start"], "the first start is free; the second ran under 50 s; the third is refused"
    assert "allowance" in ctx["actions"][-1]["what"]
    ran.clear()
    ctx = {"led": {}, "actions": [], "own": st["own"], "now": 2000.0}
    keeper.refill(_Ports(tmp_path, free=5), cfg, st, ctx)
    assert ran == STARTERS, "a pass (no allowance in ctx) is not limited"


def test_g19_456_status_says_why_the_repair_was_refused():
    st = {"repair_waits": True, "repair_why": "4 jobs run, the mode allows 4"}
    assert "4 jobs run, the mode allows 4" in keeper.repair_wait_line(st)
    assert keeper.repair_wait_line({"repair_waits": False, "repair_why": "old"}) == ""
