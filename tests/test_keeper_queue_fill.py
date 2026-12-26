"""G11.38: a queued brief starts whenever a slot is free, and the keeper says WHY when it does not."""
import os
from pathlib import Path

import pytest
from test_lifecycle_keeper import NOW, Fake, ledger_row

from fieldkit.lifecycle import keeper, routing

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

CFG = {"every_min": 5, "hours": 24, "model_jobs_per_day": 400, "rules": {"queue_start": {"enabled": True, "file": "q"}}}


class QFake(Fake):
    cap = 4

    def admit(self, led, on=None):
        n = sum(1 for t in led.values() if t.get("status") == "started")
        return (n < self.cap, f"multi mode, {n} of {self.cap} running")

    def start(self, brief, **kw):
        if not self.admit(self.led)[0]:
            raise routing.ModeRefused("full")
        tid = f"T-{len(self.started) + 1}"
        self.started.append((Path(brief), kw))
        self.led[tid] = ledger_row(tid, "started", brief, "w")
        return {"id": tid, "status": "started"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "_pause", lambda: None)
    return QFake(tmp_path)


def test_a_start_that_left_no_job_is_retried_not_skipped_forever(env):
    env.queue_items = ["state/briefs/push-1450/repair2.md"]
    st = keeper.load_state()
    st["queue"]["queue:state/briefs/push-1450/repair2.md"] = "2026-11-12 11:00:00"   # remembered, but no job exists
    keeper.save_state(st)
    keeper.tick(env, CFG, NOW)
    assert [b.name for b, _ in env.started] == ["repair2.md"]


def test_a_skipped_brief_says_why(env):
    env.queue_items = ["state/briefs/row-G1.md"]
    env.led["T-9"] = ledger_row("T-9", "started", "state/briefs/other.md", "w", title="row G1 work")
    r = keeper.tick(env, CFG, NOW)
    assert not env.started and any("row-G1.md" in w and "G1 already runs" in w for w in r["why"]), r["why"]


def test_a_refused_brief_is_said_every_tick_with_the_reason_but_not_started_again(env):
    env.queue_items = ["state/briefs/bad.md"]
    real = env.start
    env.start = lambda b, **kw: (_ for _ in ()).throw(ValueError("BriefRefused: no plan item"))
    keeper.tick(env, CFG, NOW)
    env.start = real
    r = keeper.tick(env, CFG, NOW + 300)
    assert not env.started and any("bad.md" in w and "refused" in w for w in r["why"]), r["why"]


def test_soak_a_day_never_leaves_a_slot_empty_while_the_queue_has_work(env):
    env.queue_items = [f"state/briefs/b{i}.md" for i in range(40)]
    now = NOW
    for tick in range(288):                                   # one day, a tick every 5 minutes
        for t in list(env.led.values()):                      # every job lasts three ticks
            if t["status"] == "started" and tick % 3 == 0:
                t["status"] = "done"
        now += 300
        for _ in range(env.cap):                              # one brief starts per rule pass
            keeper.tick(env, CFG, now)
        busy = sum(1 for t in env.led.values() if t["status"] == "started")
        left = len(env.queue_items) - len(env.started)
        assert busy == env.cap or left == 0, f"tick {tick}: {busy} busy, {left} queued"
        if left == 0:
            break
    assert len(env.started) == 40


def _brief(env, name, written):
    f = Path(env.repo) / "state" / "briefs" / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("a brief", encoding="utf-8")
    os.utime(f, (written, written))
    return f"state/briefs/{name}"


def _started_before(env, brief, stamp, at):
    env.queue_items = [brief]
    env.led["T-9"] = ledger_row("T-9", "failed", brief, "w", at=at)
    st = keeper.load_state()
    st["queue"]["queue:" + brief] = stamp
    keeper.save_state(st)


def test_a_rewritten_brief_starts_again(env):
    """2026-12-24: the remembered start was taken out and then read again, a KeyError, and no brief after it started."""
    b = _brief(env, "again.md", NOW - 60)
    _started_before(env, b, "2026-11-12 10:00:00", "2026-11-12 10:00:05")
    r = keeper.tick(env, CFG, NOW)
    assert [x.name for x, _ in env.started] == ["again.md"], r["why"]


def test_a_brief_written_while_the_pass_that_starts_it_runs_is_not_a_new_round(env):
    b = _brief(env, "same.md", NOW - 7199)                    # one second after the pass began, 15 before its job did
    _started_before(env, b, "2026-11-12 10:00:00", "2026-11-12 10:00:16")
    r = keeper.tick(env, CFG, NOW)
    assert not env.started and any("same.md" in w and "skipped, started" in w for w in r["why"]), r["why"]


def test_a_brief_recorded_as_done_is_named_and_never_started_again(env):
    env.queue_items = ["state/briefs/finished.md"]
    st = keeper.load_state()
    st["done"]["queue:state/briefs/finished.md"] = "2026-11-12 11:00:00"
    keeper.save_state(st)
    r = keeper.tick(env, CFG, NOW)
    assert not env.started and any("finished.md: skipped, already done" in w for w in r["why"]), r["why"]
