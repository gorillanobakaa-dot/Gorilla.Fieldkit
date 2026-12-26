"""The queue of ordered briefs and the repairs nobody ordered take turns for a free place, and the keeper's two short
answers say what is true (2026-12-23: 15 queued briefs, none started in 45 minutes: every pass gave the free place to a
repair of a red pull request; `keeper status` said "38 task(s) running" with 4 at work; a pass run by hand while
another pass ran said "open work, nothing to move on")."""
import os

from fieldkit.lifecycle import keeper

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

ORDER = ["main_red", "waiting_start", "plan_flip", "job_truth", "red_fix", "died_restart", "queue_start", "wake"]


def test_g17_91_with_nothing_queued_the_order_stays():
    assert keeper.turn_order(ORDER, {"T1": {"rule": "red_fix", "at": 5}}, False) == ORDER


def test_g17_91_a_queued_brief_goes_before_the_repairs_when_the_last_start_was_a_repair():
    got = keeper.turn_order(ORDER, {"T1": {"rule": "queue_start", "at": 5}, "T2": {"rule": "red_fix", "at": 9}}, True)
    assert got == ["main_red", "waiting_start", "plan_flip", "queue_start", "job_truth", "red_fix", "died_restart", "wake"]
    assert sorted(got) == sorted(ORDER), "no rule is lost or run twice"
    assert keeper.turn_order(ORDER, {}, True)[3] == "queue_start", "nothing started yet: the ordered work goes first"


def test_g17_91_after_a_start_from_the_queue_the_repair_has_its_turn():
    own = {"T1": {"rule": "red_fix", "at": 5}, "T2": {"rule": "queue_start", "at": 9}}
    assert keeper.turn_order(ORDER, own, True) == ORDER


def test_g17_91_only_a_brief_never_started_counts_as_waiting():
    class Ports:
        def queue(self, rel):
            return ["a.md", "b.md"]
    cfg = {"rules": {"queue_start": {"enabled": True}}}
    assert keeper.queue_waits(Ports(), cfg, {"done": {}, "queue": {}}) is True
    assert keeper.queue_waits(Ports(), cfg, {"done": {"queue:a.md": 1}, "queue": {"queue:b.md": "2026-12-23 04:00"}}) is False
    assert keeper.queue_waits(Ports(), {"rules": {}}, {"done": {}, "queue": {}}) is False, "the rule is off: nothing changes"


class _Ports:
    def __init__(self, repo):
        self.repo = str(repo)

    def __getattr__(self, name):
        return lambda *a, **k: []

    def ledger(self):
        return {}

    def queue(self, rel):
        return ["ordered.md"]


def test_g17_91_three_passes_one_free_place_each_the_queue_and_the_repair_alternate(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    took = []

    def rule(name):
        def run(p, rc, st, ctx):
            if ctx.get("place_taken"):
                return []                                             # one free place per pass
            ctx["place_taken"] = True
            took.append(name)
            ctx["own"][f"T{len(took)}"] = {"rule": name, "key": name, "at": ctx["now"]}
            return []
        return run
    monkeypatch.setattr(keeper, "slots_alarm", lambda *a: None)
    monkeypatch.setattr(keeper, "is_open", lambda *a: False)
    monkeypatch.setattr(keeper, "RULES", {"red_fix": rule("red_fix"), "queue_start": rule("queue_start")})
    cfg = {"every_min": 5, "hours": 24, "rules": {"red_fix": {"enabled": True}, "queue_start": {"enabled": True}}}
    for now in (1000.0, 2000.0, 3000.0):
        keeper.tick(_Ports(tmp_path), cfg, now=now)
    assert took == ["queue_start", "red_fix", "queue_start"], "each takes the free place in turn; neither starves"


def test_g17_91_a_pass_by_hand_beside_a_running_pass_says_so_and_claims_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    (tmp_path / "keeper.lock").write_text(str(os.getpid()), encoding="utf-8")       # a pass that is alive holds it
    assert keeper.main(["tick", "--dry-run"]) == 0
    said = capsys.readouterr().out
    assert f"another pass is running now (process {os.getpid()}, since " in said and "looked at nothing" in said
    assert "nothing to move on" not in said
    assert (tmp_path / "keeper.lock").exists(), "the running pass keeps its lock"


def test_g17_91_status_counts_the_busy_places_not_the_old_ledger_rows(monkeypatch, capsys):
    led = {f"T{i}": {"id": f"T{i}", "status": "started"} for i in range(38)}
    assert keeper.places_line(led, cap=4, live=4) == ("4 of 4 job place(s) busy; 34 older job(s) are still marked started "
                                                      "in the ledger and hold no place")
    assert keeper.places_line({"T1": {"id": "T1", "status": "started"}}, cap=4, live=1) == "1 of 4 job place(s) busy"

    class Ports:
        def timer_state(self):
            return True
    monkeypatch.setattr(keeper, "Ports", Ports)
    monkeypatch.setattr(keeper.tasks, "ledger", lambda: led)
    monkeypatch.setattr(keeper, "last_actions", lambda n: [])
    monkeypatch.setattr(keeper, "places_line", lambda led: "2 of 4 job place(s) busy")
    assert keeper.main(["status"]) == 0
    said = capsys.readouterr().out
    assert "keeper timer ACTIVE; 2 of 4 job place(s) busy" in said and "task(s) running" not in said
