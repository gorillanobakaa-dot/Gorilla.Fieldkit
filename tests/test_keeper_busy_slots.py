"""Keeper item list of 2026-12-16 (G12.3, G15.46 items 10-11): the keeper keeps every job slot busy with no person and no
model watching. One test per cause, plus a simulated day with Zero asleep."""
import json

import pytest
from test_lifecycle_keeper import NOW, Fake, ledger_row, pr
from test_slotfill import SlotFake

from fieldkit.autopilot import checkpoint
from fieldkit.lifecycle import costguard, keeper, slotfill

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

CFG = {"every_min": 5, "hours": 24, "model_jobs_per_day": 4, "rules": {
    "queue_start": {"enabled": True, "file": "q"}, "slot_fill": {"enabled": True, "rows_per_job": 1},
    "red_fix": {"enabled": True}, "died_restart": {"enabled": True, "max_restarts": 1},
    "wake": {"enabled": True, "headless_after_min": 45, "max_per_day": 4, "plan": "G15.4", "model": "sonnet",
             "states": ["RED", "STALLED"]}}}


def rows_status(n):
    body = "\n".join(f"| F{i} | Fieldkit | TODO | {i} | Row number {i} of the plan work |" for i in range(1, n + 1))
    return ("# s\n\n- original plan (stages A-F): 0 left\n- added (stage G): 0 left\n\n## Open rows (x)\n\n"
            "| Row | Repository | State | Line | What |\n|---|---|---|---|---|\n" + body + "\n")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "_pause", lambda: None)
    return SlotFake(tmp_path)


def test_1_six_free_slots_ten_rows_one_refused_brief_gives_six_starts_in_one_tick(env):
    env.status.write_text(rows_status(10), encoding="utf-8")
    env.free = 6
    real = env.start

    def start(brief, **kw):
        if "row-F1.md" in str(brief):
            raise ValueError("BriefRefused: no plan item")
        return real(brief, **kw)
    env.start = start
    r = keeper.tick(env, CFG, NOW)
    assert len(env.started) == 6, [a["what"] for a in r["actions"]]
    assert any("BriefRefused" in a["what"] for a in r["actions"]), "the refusal is said, and did not stop the tick"


def test_2_red_pr_with_no_plan_row_and_a_free_slot_starts_a_repair_job_beyond_the_daily_cap(env):
    env.pr_list = [pr(5, "r1", "fix/a")]
    env.ci = {"r1": ("red", "")}
    env.own = {"fix/a": ["r1"]}
    env.master.write_text("| Step | What | State |\n|---|---|---|\n", encoding="utf-8")
    env.status.write_text(rows_status(0), encoding="utf-8")
    st = keeper.load_state()
    st["own"] = {f"T-{i}": {"rule": "died_restart", "at": NOW - 60} for i in range(9)}   # the cap of unasked jobs is used up
    keeper.save_state(st)
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1 and "fix-pr5" in env.started[0][0].name


def test_2b_a_conflicting_pr_gets_a_repair_job(env):
    env.status.write_text(rows_status(0), encoding="utf-8")
    env.pr_list = [pr(6, "c1", "fix/b", state="DIRTY")]
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1 and env.started[0][0].name.startswith("conflict-pr6")
    assert "ship ci-wait 6 --merge" in env.started[0][0].read_text(encoding="utf-8")


def test_3_a_wake_reaches_zero_by_note_and_a_red_pr_is_started_by_the_keeper_when_zero_does_not_act(env):
    notes = []
    env.wake_zero = notes.append
    env.status.write_text(rows_status(0), encoding="utf-8")
    env.pr_list = [pr(10, "u1", "fix/z")]
    env.ci = {"u1": ("red", "")}
    env.led = {"T-1": ledger_row("T-1", "done", "/b", "/w", branch="fix/z")}   # red, nobody can prove it is its own fault
    keeper.tick(env, CFG, NOW)
    assert any("red-unproven" in n or "PR 10" in n for n in notes), "the net note starts a Zero turn"
    assert env.started == []
    keeper.tick(env, CFG, NOW + 400)                 # Zero did not act within a tick: the keeper does the deterministic part
    assert len(env.started) == 1


def test_3b_the_failed_jobs_of_main_reach_zero_uncut(env):
    """G19.174: the note to Zero cut each line at 140 characters, so the second failed job of main was lost there."""
    notes, jobs = [], [f"windows-test-history-{i}" for i in range(20)]
    env.wake_zero = notes.append
    env.status.write_text(rows_status(0), encoding="utf-8")
    env.main_state = lambda: {"state": "red", "pending": True, "newer_head": True, "first_red": "a" * 40, "newest_red": "a" * 40,
                              "last_green": "b" * 40, "url": "u", "merges": [], "failed_jobs": jobs}
    cfg = {**CFG, "rules": {**CFG["rules"], "main_red": {"enabled": True, "cancel_rest": False}}}
    keeper.tick(env, cfg, NOW)
    said = [n for n in notes if "main is red at" in n]           # other rules may say something of their own
    assert len(said) == 1 and all(j in said[0] for j in jobs), notes
    keeper.tick(env, cfg, NOW + 300)
    assert len([n for n in notes if "main is red at" in n]) == 1, "said once for one run"


def test_4_a_died_job_whose_checkpoint_says_done_is_never_restarted(env, tmp_path):
    brief, wt = tmp_path / "b.md", tmp_path / "wt"
    brief.write_text("# job\nPLAN ITEM: G15.4\n", encoding="utf-8")
    wt.mkdir()
    env.led = {"T-20261216-113824-3559e5": ledger_row("T-20261216-113824-3559e5", "died", brief, wt)}
    env.work = {"T-20261216-113824-3559e5": "uncommitted work in the worktree"}
    env.status.write_text(rows_status(0), encoding="utf-8")
    env.checkpoint_status = lambda t: "done"
    keeper.tick(env, CFG, NOW)
    assert env.started == []


def test_4b_settle_reads_the_checkpoint(tmp_path, monkeypatch):
    from fieldkit.lifecycle import tasks
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda *a, **k: tmp_path)
    checkpoint.save(tmp_path / "state" / "jobs" / "T-x" / "work", {"status": "done"})
    assert tasks._checkpoint_done({"id": "T-x"}) and not tasks._checkpoint_done({"id": "T-y"})


def test_4c_done_checkpoint_with_uncommitted_work_is_not_done(tmp_path, monkeypatch):
    import subprocess
    from fieldkit.lifecycle import tasks
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda *a, **k: tmp_path)
    checkpoint.save(tmp_path / "state" / "jobs" / "T-d" / "work", {"status": "done"})
    wt = tmp_path / "wt"
    wt.mkdir()
    subprocess.run(["git", "init", "-q", str(wt)], check=True)
    (wt / "fix.py").write_text("x = 1\n", encoding="utf-8")
    assert not tasks._checkpoint_done({"id": "T-d", "worktree": str(wt)})      # staged/untracked work: resume it
    assert tasks._checkpoint_done({"id": "T-d", "worktree": str(tmp_path / "gone")})  # worktree removed: done


def test_5_retire_idle_never_retires_the_deputy_seat(monkeypatch):
    from fieldkit.zero import net
    monkeypatch.setattr(net, "load_net", lambda *a, **k: {"2ic": {"station": "claude:dc765c50@M"}})
    monkeypatch.setattr(costguard, "is_zero", lambda s: False)
    assert costguard.is_seat("claude:dc765c50@M") and not costguard.is_seat("claude:aaaa1111@M")


def test_6_empty_slots_with_work_for_ten_minutes_is_an_alarm_that_exits_3(env, tmp_path, monkeypatch):
    from fieldkit.github import findings
    env.status.write_text(rows_status(3), encoding="utf-8")
    env.slot = False                                  # nothing can start (e.g. every start refused): the alarm must still show
    env.free_slots = lambda led: 2
    keeper.tick(env, CFG, NOW)
    assert keeper.slots_alarm_text() == ""            # not yet 10 minutes
    keeper.tick(env, CFG, NOW + 700)
    assert "SLOTS EMPTY" in keeper.slots_alarm_text()
    monkeypatch.setattr(findings, "load_all", lambda *a, **k: [])
    assert findings.main([]) == 3
    env.free_slots = lambda led: 0
    keeper.tick(env, CFG, NOW + 800)
    assert keeper.slots_alarm_text() == ""


def test_7_a_simulated_day_zero_asleep_slots_never_empty_more_than_a_tick_and_every_red_pr_is_repaired(env):
    env.status.write_text(rows_status(30), encoding="utf-8")
    running = {}
    env.free = 3
    env.admit = lambda led, on=None: (len(running) < 3, "")
    env.free_slots = lambda led: 3 - len(running)
    real = env.start

    def start(brief, **kw):
        rec = real(brief, **kw)
        running[rec["id"]] = 1
        return rec
    env.start = start
    env.started_n = 0
    empty_ticks, reds, now = 0, 0, NOW
    for tick_no in range(288):                        # 24 h of 5-minute ticks
        if tick_no % 3 == 0 and running:              # a job ends
            running.pop(next(iter(running)))
        if tick_no in (40, 120, 200):                 # a PR goes red, nobody proves it, Zero never answers
            reds += 1
            env.pr_list.append(pr(100 + tick_no, f"h{tick_no}", f"fix/r{tick_no}"))
            env.ci[f"h{tick_no}"] = ("red", "")
            env.own[f"fix/r{tick_no}"] = [f"h{tick_no}"]
            env.led["T-p"] = ledger_row("T-p", "done", "/b", "/w", branch=f"fix/r{tick_no}")
        env.free = 3 - len(running)
        before = len(env.started)
        keeper.tick(env, CFG, now)
        env.started_since = len(env.started) - before
        if len(running) < 3 and len(env.started) == before and slotfill.startable(env.plan_rows()):
            empty_ticks += 1
        now += 300
    repairs = [b for b, _ in env.started if b.name.startswith("fix-pr")]
    assert len(repairs) == reds
    assert empty_ticks <= 1, f"{empty_ticks} ticks left a slot empty with rows open"


def test_g17_107_sweep_never_names_the_deputy_seat_though_it_is_idle(monkeypatch):
    from fieldkit.zero import net
    seat, other = "claude:dc765c50@M", "claude:aaaa1111@M"
    monkeypatch.setattr(net, "load_net", lambda *a, **k: {"2ic": {"station": seat}})
    monkeypatch.setattr(costguard, "is_zero", lambda s: False)
    monkeypatch.setattr(costguard, "_read", lambda *a, **k: {})
    monkeypatch.setattr(costguard, "transcripts", lambda st: {s: "x" for s in st})
    monkeypatch.setattr(costguard, "measure", lambda *a, **k: {"idle_s": 10 ** 6, "tokens": 0, "model": "m"})
    monkeypatch.setattr(costguard, "retired", lambda s: None)
    monkeypatch.setattr(costguard, "retire", lambda *a, **k: pytest.fail("the clock retired a session"))
    monkeypatch.setattr(costguard, "start_pending", lambda *a, **k: None)
    pol = {"wake": {"cache_ttl_s": 60}}
    assert [r["session"] for r in costguard.sweep(1, {seat: {}, other: {}}, pol)] == [other]


def test_an_ended_job_whose_checkpoint_says_done_is_done_and_not_died(monkeypatch):
    from fieldkit.lifecycle import tasks
    led = {i: {"id": i, "status": "started", "on": "here", "pid": 42, "log": "", "title": "x"} for i in ("T-done", "T-not")}
    monkeypatch.setattr(tasks, "_checkpoint_done", lambda t: t["id"] == "T-done")
    tasks.settle(led, alive=lambda pid: False, merged=lambda *a: "")
    assert (led["T-done"]["status"], led["T-not"]["status"]) == ("done", "died")


def test_g19_480_an_ended_repair_job_that_left_the_head_is_offered_again_up_to_the_limit(env):
    env.status.write_text(rows_status(0), encoding="utf-8")
    env.pr_list = [pr(6, "c1", "fix/b", state="DIRTY")]
    for _ in range(keeper.CONFLICT_TRIES + 2):
        keeper.tick(env, CFG, NOW)
        env.led = {}                     # the job ended: nothing live, head unchanged
    assert len(env.started) == keeper.CONFLICT_TRIES
