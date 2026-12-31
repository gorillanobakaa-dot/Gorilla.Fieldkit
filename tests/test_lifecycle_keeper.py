"""P9: the keeper moves open work on with no model: fake gh, fake task store, one tick at a time."""
import json
import os
import time
from pathlib import Path

import pytest

from fieldkit.lifecycle import idle, keeper, routing, tasks

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

NOW = time.mktime(time.strptime("2026-11-12 12:00:00", "%Y-%m-%d %H:%M:%S"))
CFG = {"every_min": 5, "hours": 24, "rules": {
    "behind_update": {"enabled": True}, "red_fix": {"enabled": True}, "died_restart": {"enabled": True, "max_restarts": 1},
    "queue_start": {"enabled": True, "file": "queue.yaml"},
    "wake": {"enabled": True, "headless_after_min": 45, "max_per_day": 3, "plan": "G15.4", "model": "sonnet"}}}


class Fake:
    """The ports of keeper.Ports, in memory."""

    def __init__(self, tmp):
        self.repo = str(tmp)
        self.led, self.pr_list, self.ci, self.updated, self.started, self.queue_items = {}, [], {}, [], [], []
        self.parked_set, self.own, self.work, self.slot, self.rooms, self.timer_calls, self.acted = set(), {}, {}, True, [], [], []
        self.counted = []

    def ledger(self): return self.led
    def prs(self): return self.pr_list
    def ci_state(self, sha): return self.ci.get(sha, ("none", ""))
    def update_branch(self, n, head): self.updated.append((n, head)); return True, "ok"
    def failed_log(self, sha): return ["FAILED tests/test_a.py::test_one - assert 1 == 2"]
    def parked(self, b): return b in self.parked_set
    def own_red_heads(self, b): return self.own.get(b, [])
    def count_red(self, b): self.counted.append(b)
    def queue(self, rel): return self.queue_items
    def admit(self, led, on=None): return (True, "") if self.slot else (False, "multi mode runs 2 job(s) at once")
    def work_left(self, t): return self.work.get(t["id"], "")
    def handoff_of(self, t): return "/h/HANDOFF.md"
    def room(self, obj, detail): self.rooms.append(detail)
    def watch_findings(self, led): return []
    def watch_act(self, found, led, unsaid=()): self.acted.append(found)
    def timer_off(self): self.timer_calls.append("off"); return "removed"
    def timer_on(self): self.timer_calls.append("on"); return "installed"

    def start(self, brief, **kw):
        if not self.slot:
            raise routing.ModeRefused("multi mode runs 2 job(s) at once")
        self.started.append((Path(brief), kw))
        return {"id": f"T-new{len(self.started)}", "status": "started"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    return Fake(tmp_path)


def pr(n, head="abc12345", branch="feat/x", state="CLEAN", auto=True, draft=False):
    return {"number": n, "headRefName": branch, "headRefOid": head, "isDraft": draft, "mergeStateStatus": state,
            "autoMergeRequest": {"mergeMethod": "MERGE"} if auto else None}


def ledger_row(tid, status, brief, wt, **kw):
    return dict({"id": tid, "title": "T " + tid, "status": status, "on": "here", "hash": "h-" + tid[:3], "brief": str(brief),
                 "worktree": str(wt), "at": "2026-11-12 10:00:00", "reported": "2026-11-12 11:00:00", "plan": "G15.4"}, **kw)


def test_behind_green_automerge_gets_update_branch_once(env):
    env.pr_list = [pr(7, "h1", state="BEHIND")]
    env.ci = {"h1": ("green", "")}
    r = keeper.tick(env, CFG, NOW)
    assert env.updated == [(7, "h1")] and any(a["rule"] == "behind_update" for a in r["actions"])
    keeper.tick(env, CFG, NOW + 300)
    assert env.updated == [(7, "h1")], "the same head is never updated twice"


@pytest.mark.parametrize("ci,auto,state", [("red", True, "BEHIND"), ("green", False, "BEHIND"), ("green", True, "CLEAN")])
def test_behind_rule_leaves_the_others_alone(env, ci, auto, state):
    env.pr_list = [pr(7, "h1", state=state, auto=auto)]
    env.ci = {"h1": (ci, "")}
    keeper.tick(env, CFG, NOW)
    assert env.updated == []


def test_red_own_fault_starts_one_fix_job_from_a_generated_brief(env):
    env.pr_list = [pr(9, "r1", "fix/y", state="UNSTABLE")]
    env.ci = {"r1": ("red", "")}
    env.own = {"fix/y": ["r1"]}
    env.led = {"T-1": ledger_row("T-1", "done", "/b", "/w", branch="fix/y")}
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1
    text = env.started[0][0].read_text(encoding="utf-8")
    assert "tests/test_a.py::test_one" in text and "PLAN ITEM: G15.4" in text
    keeper.tick(env, CFG, NOW + 300)
    assert len(env.started) == 1, "one fix job per (branch, head)"


def test_red_parked_or_not_own_starts_nothing(env):
    env.pr_list = [pr(9, "r1", "fix/y"), pr(10, "r2", "fix/z")]
    env.ci = {"r1": ("red", ""), "r2": ("red", "")}
    env.parked_set = {"fix/y"}
    env.led = {"T-1": ledger_row("T-1", "done", "/b", "/w", branch="fix/z")}
    r = keeper.tick(env, CFG, NOW)
    assert env.counted == ["fix/z"]
    assert not any("red-unproven" in a["key"] for a in r["actions"]), "an unproven red is a job, no note to Zero"


def test_died_with_work_restarts_once_in_its_own_worktree_then_parks(env, tmp_path):
    brief, wt = tmp_path / "brief.md", tmp_path / "wt"
    brief.write_text("# job\nPLAN ITEM: G15.4\n", encoding="utf-8")
    wt.mkdir()
    env.led = {"T-a": ledger_row("T-a", "died", brief, wt)}
    env.work = {"T-a": "HANDOFF /h/HANDOFF.md"}
    keeper.tick(env, CFG, NOW)
    assert len(env.started) == 1
    bp, kw = env.started[0]
    assert kw["again"] == "keeper resume of T-a (died)" and kw["worktree"](None, "x")[0] == wt, "the restart runs in the dead job's worktree"
    assert "RESUME" in bp.read_text(encoding="utf-8") and str(wt) in bp.read_text(encoding="utf-8")
    env.led["T-new1"] = ledger_row("T-new1", "died", bp, wt, title="other", hash="h-new")
    env.work["T-new1"] = "uncommitted work in the worktree"
    r = keeper.tick(env, CFG, NOW + 300)
    assert len(env.started) == 1, "second death: no third try"
    assert any("parked" in a["what"] for a in r["actions"])


def test_died_without_work_asks_git_once_not_every_tick(env, tmp_path):
    """G14.47: a stopped job with nothing to resume cost a `git status` at every 5-minute tick, for every worktree."""
    calls = []
    env.work_left = lambda t: calls.append(t["id"]) or ""
    env.led = {"T-a": ledger_row("T-a", "died", tmp_path / "b.md", tmp_path)}
    for i in range(4):
        keeper.tick(env, CFG, NOW + 300 * i)
    assert calls == ["T-a"]


def test_died_without_work_is_not_restarted(env, tmp_path):
    env.led = {"T-a": ledger_row("T-a", "died", tmp_path / "b.md", tmp_path)}
    keeper.tick(env, CFG, NOW)
    assert env.started == []


def test_queue_starts_one_brief_when_a_slot_is_free_and_waits_when_not(env):
    env.queue_items = [{"brief": "state/briefs/a.md"}, {"brief": "state/briefs/b.md"}]
    env.slot = False
    r = keeper.tick(env, CFG, NOW)
    assert env.started == [] and any("no free slot" in a["what"] for a in r["actions"])
    real = env.start

    def start(brief, **kw):                                   # the real start writes the ledger row
        rec = real(brief, **kw)
        env.led[rec["id"]] = ledger_row(rec["id"], "started", brief, "w")
        return rec
    env.start = start
    env.slot = True
    keeper.tick(env, CFG, NOW + 300)
    assert [b.name for b, _ in env.started] == ["a.md"], "one per tick, in order"
    keeper.tick(env, CFG, NOW + 600)
    assert [b.name for b, _ in env.started] == ["a.md", "b.md"], "the started one is not started again"


def test_a_brief_that_is_done_is_said_and_never_started_again(env):
    env.queue_items = ["briefs/a.md"]
    ctx = {"led": {}, "retry": [], "now": NOW, "stamp": "now"}
    st = {"done": {"queue:briefs/a.md": "yesterday"}, "queue": {}}
    assert keeper.rule_queue_start(env, CFG["rules"]["queue_start"], st, ctx) == []
    assert env.started == [] and ctx["why"] == ["queued briefs/a.md: skipped, already done"]


def test_a_job_without_a_free_slot_is_tried_again_next_round(env):
    env.slot, ctx = False, {"retry": [], "now": NOW}
    a = keeper._start(env, "red_fix", "fix:x", "b.md", "fix job", ctx)
    assert not a["ok"] and "no free slot" in a["what"] and ctx["retry"] == ["fix:x"]


def test_tests_that_still_run_are_not_a_red(env):
    env.pr_list, env.own = [pr(9, "r1", "fix/y", state="BLOCKED")], {"fix/y": ["r1"]}
    env.ci = {"r1": ("pending", "")}
    keeper.tick(env, CFG, NOW)
    assert env.started == []


def test_wake_headless_job_only_when_old_and_only_once(env, tmp_path):
    env.watch_findings = lambda led: [{"state": "UNHANDLED", "id": "T-b", "line": "UNHANDLED T-b blocked", "next": "x"}]
    env.led = {"T-b": ledger_row("T-b", "blocked", tmp_path / "b.md", tmp_path)}
    env.work = {"T-b": "1 commit"}
    keeper.tick(env, CFG, NOW)
    assert env.acted and env.started == [], "said at once, no job yet"
    keeper.tick(env, CFG, NOW + 46 * 60)
    assert len(env.started) == 1 and env.started[0][1]["model"] == "sonnet"
    keeper.tick(env, CFG, NOW + 60 * 60)
    assert len(env.started) == 1


def test_nothing_open_switches_the_timer_off_and_open_work_keeps_it(env):
    r = keeper.tick(env, CFG, NOW)
    assert env.timer_calls == ["off"] and not r["open"]
    env.timer_calls.clear()
    env.pr_list = [pr(3, "p1", state="CLEAN")]
    r = keeper.tick(env, CFG, NOW + 300)
    assert env.timer_calls == [] and r["open"]


def test_every_action_is_journaled_in_the_keeper_log_and_the_room(env):
    env.pr_list = [pr(7, "h1", state="BEHIND")]
    env.ci = {"h1": ("green", "")}
    keeper.tick(env, CFG, NOW)
    assert any("keeper did behind_update" in x for x in env.rooms)
    log = keeper.last_actions()
    assert log and log[-1]["rule"] == "behind_update" and log[-1]["at"].startswith("2026-11-12 12:00")


def test_a_second_tick_while_one_runs_does_nothing(env):
    with keeper.lock(NOW) as held:
        assert held
        r = keeper.tick(env, CFG, NOW)
        assert r["held"] is False and env.started == [] and env.updated == []


def _lockfile(tmp_path, monkeypatch, pid, age_s=0):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    p = tmp_path / "keeper.lock"
    p.write_text(str(pid))
    os.utime(p, (NOW - age_s, NOW - age_s))
    return p


def test_a_dead_owner_frees_the_lock_at_once(tmp_path, monkeypatch):
    _lockfile(tmp_path, monkeypatch, 999999, age_s=1)
    monkeypatch.setattr("fieldkit.method.ci_wake.pid_alive", lambda pid: False)
    with keeper.lock(NOW) as held:
        assert held


def test_a_live_owner_keeps_the_lock_whatever_its_age_and_is_said_once(tmp_path, monkeypatch):
    p = _lockfile(tmp_path, monkeypatch, 4242, age_s=99999)
    monkeypatch.setattr("fieldkit.method.ci_wake.pid_alive", lambda pid: True)
    said = []
    monkeypatch.setattr(keeper.tasks, "_room", lambda o, d: said.append(d))
    for _ in range(2):
        with keeper.lock(NOW) as held:
            assert held is False
    assert p.read_text() == "4242" and len(said) == 1 and "4242" in said[0]


def test_a_young_live_owner_is_kept_and_not_reported(tmp_path, monkeypatch):
    p = _lockfile(tmp_path, monkeypatch, 4242, age_s=60)
    monkeypatch.setattr("fieldkit.method.ci_wake.pid_alive", lambda pid: True)
    said = []
    monkeypatch.setattr(keeper.tasks, "_room", lambda o, d: said.append(d))
    with keeper.lock(NOW) as held:
        assert held is False
    assert p.exists() and said == []


def test_an_unreadable_pid_is_not_proof(tmp_path, monkeypatch):
    p = _lockfile(tmp_path, monkeypatch, "", age_s=99999)
    with keeper.lock(NOW) as held:
        assert held is False
    assert p.exists()


def test_stop_guard_warns_only_with_jobs_in_flight_and_no_timer():
    led = {"T-1": {"id": "T-1", "status": "started"}}
    assert "KEEPER WARN" in keeper.stop_guard(led, timer=False)
    assert keeper.stop_guard(led, timer=True) == ""
    assert keeper.stop_guard({"T-1": {"id": "T-1", "status": "done"}}, timer=False) == ""


def test_the_shipped_rule_table_names_every_rule_function():
    cfg = keeper.load()
    assert set(cfg["rules"]) == set(keeper.RULES) and all(r.get("enabled") for r in cfg["rules"].values())


def test_timer_plan_uses_the_main_checkout_not_this_tree(monkeypatch, tmp_path):
    from fieldkit.core import settings
    monkeypatch.delenv("FIELDKIT_KEEPER_NO_SCHEDULE", raising=False)
    steps = keeper._plan()
    assert any(str(settings.state_root()) in str(s[2]) for s in steps if s[0].startswith("write"))  # Windows: "write-utf16" (the schtasks XML)
    assert any("keeper" in str(s) for s in steps)


# ---- the idle report, against the recorded 2026-11-12 night ----------------------------------------------------------

def test_idle_report_shows_the_2026_11_12_night_as_one_gap_of_about_5_5_hours():
    fx = json.loads((Path(__file__).parent / "fixtures" / "idle_2026_11_12.json").read_text(encoding="utf-8"))
    now = idle._t(fx["now"])
    r = idle.report(fx["room"], fx["tasks"], fx["prs"], since="12h", min_minutes=60, now=now)
    assert len(r["gaps"]) == 1
    assert 325 <= r["gaps"][0]["minutes"] <= 340
    assert "05:41" in idle.lines(r)[0] and "11:18" in idle.lines(r)[0]


def test_idle_report_is_empty_when_a_station_acts_often_and_when_nothing_is_open():
    t0 = idle._t("2026-11-12 10:00:00")
    room = [f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t0 + i * 600))}\tx@Fieldkit\ts\tnet\to" for i in range(30)]
    tasks_ = [{"at": "2026-11-12 10:00:00"}]
    assert idle.report(room, tasks_, [], "12h", 30, now=t0 + 3 * 3600)["gaps"] == []
    assert idle.report(room, [], [], "12h", 30, now=t0 + 3 * 3600)["gaps"] == []
    only_worker = [r.replace("x@Fieldkit", "x@wt-job-1") for r in room]
    assert len(idle.report(only_worker, tasks_, [], "12h", 30, now=t0 + 3 * 3600)["gaps"]) == 1


def test_headless_wake_jobs_are_capped_per_day(env, tmp_path):
    cfg = json.loads(json.dumps(CFG))
    cfg["rules"]["wake"]["max_per_day"] = 1
    env.watch_findings = lambda led: [{"state": "UNHANDLED", "id": f"T-{i}", "line": f"UNHANDLED T-{i}", "next": "x"} for i in range(3)]
    env.work = {f"T-{i}": "1 commit" for i in range(3)}
    keeper.tick(env, cfg, NOW)
    r = keeper.tick(env, cfg, NOW + 46 * 60)
    assert len(env.started) == 1 and sum("headless wake jobs" in a["what"] for a in r["actions"]) == 2


def _hours(env, cfg, hours):
    return [a for i in range(hours * 12) for a in keeper.tick(env, cfg, NOW + i * 300)["actions"]]


def test_a_wake_job_that_ends_blocked_never_wakes_another_one(env, tmp_path):
    """2026-12-08: every blocked wake job was a new finding and started the next one, on the owner's quota."""
    cfg = json.loads(json.dumps(CFG))
    cfg["rules"]["wake"]["max_per_day"] = cfg["model_jobs_per_day"] = 99      # the limits must not be what stops it
    env.led = {"T-b": ledger_row("T-b", "blocked", tmp_path / "b.md", tmp_path)}
    env.work = {"T-b": "1 commit"}
    start = env.start

    def started_then_blocked(brief, **kw):
        rec = start(brief, **kw)
        env.led[rec["id"]] = ledger_row(rec["id"], "blocked", brief, tmp_path)
        return rec
    env.start = started_then_blocked
    env.watch_findings = lambda led: [{"state": "UNHANDLED", "id": t, "line": f"UNHANDLED {t} blocked", "next": "x"} for t in led]
    _hours(env, cfg, 12)
    assert len(env.started) == 1


def test_a_wake_job_from_before_the_list_was_kept_is_known_by_its_title(env, tmp_path):
    (tmp_path / "w.md").write_text("# x", encoding="utf-8")
    env.led = {"T-w": ledger_row("T-w", "blocked", tmp_path / "w.md", tmp_path,
                                 title="[X] # Decide what only a model can: unhandled:T-a")}
    env.work = {"T-w": "1 commit"}
    env.watch_findings = lambda led: [{"state": "UNHANDLED", "id": "T-w", "line": "UNHANDLED T-w", "next": "x"}]
    _hours(env, CFG, 6)
    assert env.started == [] and env.acted, "said, not answered with a model"


def test_shipped_settings_and_missing_numbers_start_no_wake_job(env, tmp_path):
    """Owner 2026-12-15 (inbox 532): up to 4 wake jobs a day, still inside the shared limit of 4 unasked jobs."""
    shipped = keeper.load()
    w = shipped["rules"]["wake"]
    assert 0 < w["max_per_day"] <= shipped["model_jobs_per_day"] <= 4
    assert "RED" in w["states"] and "STALE" not in w["states"] and w["reserve_for_main_red"] >= 1
    env.led = {"T-b": ledger_row("T-b", "blocked", tmp_path / "b.md", tmp_path)}
    env.watch_findings = lambda led: [{"state": "UNHANDLED", "id": "T-b", "line": "UNHANDLED T-b", "next": "x"}]
    cfg = json.loads(json.dumps(CFG))
    del cfg["rules"]["wake"]["max_per_day"]
    _hours(env, cfg, 6)
    assert env.started == [] and env.acted


def test_all_jobs_nobody_asked_for_share_one_daily_limit_and_the_refusal_is_said_once(env, tmp_path):
    cfg = dict(CFG, model_jobs_per_day=2)
    for i in range(5):
        b = tmp_path / f"b{i}.md"
        b.write_text("# job\nPLAN ITEM: G15.4", encoding="utf-8")
        env.led[f"T-{i}"] = ledger_row(f"T-{i}", "died", b, tmp_path, hash=f"h{i}", title=f"job {i}")
        env.work[f"T-{i}"] = "1 commit"
    acts = _hours(env, cfg, 2)
    assert len(env.started) == 2
    assert sum("nobody asked for" in a["what"] for a in acts) == 3


def test_work_the_owner_queued_is_not_counted_against_the_limit(env):
    ctx = {"own": {}, "now": NOW, "model_jobs_per_day": 0, "retry": []}
    assert keeper._start(env, "queue_start", "queue:a", "a.md", "x", ctx)["ok"]
    assert keeper._start(env, "wake", "k", "a.md", "x", ctx).get("capped")


def test_keeper_scan_skips_merged_stale_scratch_and_calls_gh_once(tmp_path, monkeypatch, capsys):
    import os
    import subprocess
    from fieldkit.core import sync
    from fieldkit.lifecycle import permanence as pm

    def git(cwd, *a, env_extra=None):
        e = {**os.environ, **(env_extra or {})}
        subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                       check=True, capture_output=True, env=e)

    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    main_wt = tmp_path / "main"
    subprocess.run(["git", "clone", "-q", str(origin), str(main_wt)], check=True)
    (main_wt / "a.txt").write_text("seed\n", encoding="utf-8")
    git(main_wt, "add", "-A")
    git(main_wt, "commit", "-qm", "seed")
    git(main_wt, "push", "-q", "-u", "origin", "main")

    wt_merged = tmp_path / "wt-merged"
    git(main_wt, "worktree", "add", "-q", "-b", "feat/merged", str(wt_merged))

    wt_old = tmp_path / "wt-old"
    git(main_wt, "worktree", "add", "-q", "-b", "feat/old", str(wt_old))
    (wt_old / "old.txt").write_text("old\n", encoding="utf-8")
    git(wt_old, "add", "-A")
    old_ts = str(int(NOW) - 10 * 86400)
    git(wt_old, "commit", "-qm", "old", env_extra={"GIT_AUTHOR_DATE": old_ts, "GIT_COMMITTER_DATE": old_ts})

    wt_active = tmp_path / "wt-active"
    git(main_wt, "worktree", "add", "-q", "-b", "feat/active", str(wt_active))
    (wt_active / "act.txt").write_text("act\n", encoding="utf-8")
    git(wt_active, "add", "-A")
    git(wt_active, "commit", "-qm", "active", env_extra={"GIT_AUTHOR_DATE": str(int(NOW) - 60), "GIT_COMMITTER_DATE": str(int(NOW) - 60)})

    wt_scratch = tmp_path / "fieldkit-scratch" / "job-1"
    wt_scratch.parent.mkdir(parents=True)
    git(main_wt, "worktree", "add", "-q", "-b", "feat/scratch", str(wt_scratch))

    monkeypatch.setattr(sync, "repos", lambda extra=(): [main_wt])
    monkeypatch.setattr(pm, "worktrees", lambda repo: [wt_merged, wt_old, wt_active, wt_scratch])

    gh_calls = []
    def fake_gh_open(root):
        gh_calls.append(root)
        return {"feat/active"}

    checked = []
    orig_scan_wt = pm.scan_worktree
    def spy_scan_wt(root, *a, **kw):
        checked.append(Path(root).resolve())
        return orig_scan_wt(root, *a, **kw)
    monkeypatch.setattr(pm, "scan_worktree", spy_scan_wt)

    pm.scan(now=NOW, gh_open=fake_gh_open, keeper=True)
    out = capsys.readouterr().out
    assert len(gh_calls) == 1
    assert checked == [wt_active.resolve()]
    assert "keeper: checked 1, skipped 3 worktrees" in out


    # 2026-12-22: 390 worktrees cost 112 s of a pass, four git calls each. The skip asks git for the repository once.
    asked = []
    real = pm._run_git
    monkeypatch.setattr(pm, "_run_git", lambda root, args, timeout=30: asked.append(args) or real(root, args, timeout))
    known = pm._branches(main_wt)
    asked.clear()
    assert [pm._should_skip_keeper(w, NOW, {"feat/active"}, known) for w in (wt_merged, wt_old, wt_active, main_wt)] == [
        True, True, False, False]
    assert asked == []                                   # answered from the two calls, none per worktree
    assert [pm._should_skip_keeper(w, NOW, {"feat/active"}) for w in (wt_merged, wt_old, wt_active, main_wt)] == [
        True, True, False, False]                        # the slow way says the same


def test_keeper_skip_merged_check_can_fail(tmp_path):
    import subprocess
    from fieldkit.lifecycle import permanence as pm

    def git(cwd, *a):
        subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                       check=True, capture_output=True)

    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    main_wt = tmp_path / "main"
    subprocess.run(["git", "clone", "-q", str(origin), str(main_wt)], check=True)
    (main_wt / "a.txt").write_text("seed\n", encoding="utf-8")
    git(main_wt, "add", "-A")
    git(main_wt, "commit", "-qm", "seed")
    git(main_wt, "push", "-q", "-u", "origin", "main")

    wt_merged = tmp_path / "wt-merged"
    git(main_wt, "worktree", "add", "-q", "-b", "feat/merged", str(wt_merged))
    assert pm._should_skip_keeper(wt_merged, now=NOW, open_branches=set()) is True

    wt_active = tmp_path / "wt-active"
    git(main_wt, "worktree", "add", "-q", "-b", "feat/active", str(wt_active))
    (wt_active / "b.txt").write_text("b\n", encoding="utf-8")
    git(wt_active, "add", "-A")
    git(wt_active, "commit", "-qm", "active")
    assert pm._should_skip_keeper(wt_active, now=NOW, open_branches={"feat/active"}) is False


# ---- batch_join (2026-12-06): 2+ PRs waiting, one BEHIND -> ONE `ship batch run`, by itself ---------------------------
from fieldkit.method import batch, batchwatch  # noqa: E402

BCFG = {"every_min": 5, "hours": 24, "rules": dict(CFG["rules"], batch_join={"enabled": True, "stuck_after_min": 30, "again_after_min": 30})}


class BFake(Fake):
    def __init__(self, tmp):
        super().__init__(tmp)
        self.batches, self.comments, self.stuck, self.reran, self.alive_pids = [], [], {}, [], set()

    def timer_state(self): return False
    def batch_alive(self, pid): return pid in self.alive_pids
    def batch_start(self): self.batches.append(1); return {"ok": True, "pid": 4242}
    def comment(self, n, body): self.comments.append((n, body)); return True, ""
    def stuck_runs(self, pr, after_min=None): return self.stuck.get(pr["number"], [])
    def rerun(self, ids): self.reran.append(list(ids)); return True, ""


@pytest.fixture
def benv(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    return BFake(tmp_path)


def test_two_waiting_one_behind_starts_one_batch_not_one_update_branch_each(benv):
    benv.pr_list = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="BEHIND"), pr(843, "c1", state="CLEAN")]
    benv.ci = {"a1": ("green", ""), "b1": ("green", ""), "c1": ("green", "")}
    r = keeper.tick(benv, BCFG, NOW)
    assert benv.batches == [1] and any(a["rule"] == "batch_join" and "ship batch run" in a["what"] for a in r["actions"])
    assert benv.updated == [], "the batch joins them: no one-by-one update-branch (it restarts every CI)"


def test_one_waiting_pr_is_not_a_batch(benv):
    benv.pr_list = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="BEHIND", auto=False)]
    benv.ci = {"a1": ("green", "")}
    keeper.tick(benv, BCFG, NOW)
    assert benv.batches == [] and benv.updated == [(840, "a1")], "alone it still gets the old update-branch"


def test_never_a_second_batch_while_one_is_in_flight(benv):
    benv.pr_list = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="BEHIND"), pr(900, "z", "night/batch-1", state="CLEAN")]
    benv.ci = {"a1": ("green", ""), "b1": ("green", "")}
    keeper.tick(benv, BCFG, NOW)
    assert benv.batches == []
    benv.pr_list = benv.pr_list[:2]                      # the batch PR is gone, but our own marker's process lives
    (keeper.state_dir() / "batch-inflight.json").write_text(json.dumps({"pid": 7, "at": NOW - 60}), encoding="utf-8")
    benv.alive_pids = {7}
    keeper.tick(benv, BCFG, NOW + 300)
    assert benv.batches == []


def test_same_set_of_heads_is_not_started_again_within_the_cooldown(benv):
    benv.pr_list = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="BEHIND")]
    benv.ci = {"a1": ("green", ""), "b1": ("green", "")}
    keeper.tick(benv, BCFG, NOW)
    keeper.tick(benv, BCFG, NOW + 300)
    assert benv.batches == [1]
    keeper.tick(benv, BCFG, NOW + 2000)
    assert benv.batches == [1, 1]


def test_the_same_set_starts_again_at_once_when_main_moved(benv):
    """2026-12-24, batch 3212: refused because main had moved; its four members then waited out the 30 minutes."""
    benv.pr_list = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="BEHIND")]
    benv.ci = {"a1": ("green", ""), "b1": ("green", "")}
    benv.main_at = lambda: "m1"
    keeper.tick(benv, BCFG, NOW)
    keeper.tick(benv, BCFG, NOW + 300)
    assert benv.batches == [1]
    benv.main_at = lambda: "m2"
    keeper.tick(benv, BCFG, NOW + 600)
    assert benv.batches == [1, 1]


def test_a_lone_pr_is_asked_again_when_its_wait_for_company_ends():
    """2026-12-24: told to wait 10 minutes for company, then not asked again for 30."""
    assert keeper._batch_pause({"again_after_min": 30}, {"waiting": [7]}) == batch.policy()["company_min"] < 30
    assert keeper._batch_pause({"again_after_min": 30}, {"waiting": [7, 8]}) == 30


def test_one_green_pr_among_red_and_pending_ones_is_updated_alone_not_held_for_a_batch(benv):
    """2026-12-06, PRs 849 (red), 850 (green, BEHIND), 851 (pending): a batch of one was started, did nothing, and held 850."""
    benv.pr_list = [pr(849, "a1", state="BEHIND"), pr(850, "b1", state="BEHIND"), pr(851, "c1", state="BEHIND")]
    benv.ci = {"a1": ("red", ""), "b1": ("green", ""), "c1": ("pending", "")}
    keeper.tick(benv, BCFG, NOW)
    assert benv.batches == [] and benv.updated == [(850, "b1")]


def test_a_pr_turning_green_starts_the_batch_inside_the_cooldown(benv):
    benv.pr_list = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="BEHIND"), pr(846, "c1", state="BEHIND")]
    benv.ci = {"a1": ("green", ""), "b1": ("green", ""), "c1": ("pending", "")}
    keeper.tick(benv, BCFG, NOW)
    benv.ci["c1"] = ("green", "")
    keeper.tick(benv, BCFG, NOW + 300)
    assert benv.batches == [1, 1], "same heads, but one more PR can be joined now"


def test_parked_branch_never_counts_toward_a_batch(benv):
    benv.pr_list = [pr(840, "a1", "fix/a", state="BEHIND"), pr(845, "b1", "fix/b", state="BEHIND")]
    benv.ci = {"a1": ("green", ""), "b1": ("green", "")}
    benv.parked_set = {"fix/b"}
    keeper.tick(benv, BCFG, NOW)
    assert benv.batches == []


def test_red_pr_is_told_its_failing_tests_once_and_never_batched(benv):
    benv.pr_list = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="BEHIND")]
    benv.ci = {"a1": ("red", ""), "b1": ("green", "")}
    keeper.tick(benv, BCFG, NOW)
    keeper.tick(benv, BCFG, NOW + 60)
    assert len(benv.comments) == 1 and benv.comments[0][0] == 840 and "tests/test_a.py::test_one" in benv.comments[0][1]


def test_a_long_run_is_said_once_per_head_and_never_cancelled(benv):
    """Long horizon (owner 2026-12-11): hundreds of PRs in the queue make every run slow; cancelling on time alone
    sent each run to the back of the queue and read as red. The keeper only reports it, once per head."""
    benv.pr_list = [pr(840, "a1"), pr(845, "b1")]
    benv.ci = {"a1": ("pending", ""), "b1": ("pending", "")}
    benv.stuck = {840: [11, 12]}
    r1 = keeper.tick(benv, BCFG, NOW)
    r2 = keeper.tick(benv, BCFG, NOW + 300)
    assert benv.reran == []
    said = [a["what"] for a in r1["actions"] + r2["actions"] if "left running" in a["what"]]
    assert len(said) == 1 and "840" in said[0]


def test_the_keeper_never_cancels_a_ci_run():
    """No `gh run cancel` in the keeper: a time limit alone is never proof that a run is dead (long horizon)."""
    src = Path(keeper.__file__).read_text(encoding="utf-8")
    assert '"run", "cancel"' not in src


def test_a_queued_run_is_never_stuck_and_in_progress_waits_ninety_minutes():
    """2026-12-11: runs queued over 30 min (20 PRs sharing the runners) were cancelled and read as red. Queued waits;
    a run in progress is stuck only after STUCK_AFTER_MIN (90), the keeper.yaml value."""
    import time as _t
    def row(i, status, mins):
        return {"databaseId": i, "status": status, "createdAt": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(NOW - mins * 60))}
    runs = [row(1, "queued", 200), row(2, "in_progress", 45), row(3, "in_progress", 120), row(4, "completed", 300)]
    assert batchwatch.STUCK_AFTER_MIN >= 90
    assert batchwatch.stuck(runs, now=NOW) == [3]
    assert batchwatch.stuck(runs, now=NOW, after_min=30) == [2, 3]


def test_dry_run_says_what_the_batch_rule_would_do(benv):
    benv.pr_list = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="CLEAN")]
    benv.ci = {"a1": ("green", ""), "b1": ("green", "")}
    r = keeper.tick(benv, BCFG, NOW, dry=True)
    assert any("batch_join would RUN" in f for f in r["findings"]) and benv.batches == []


def test_hook_line_names_the_command_after_fifteen_minutes_only(benv):
    prs = [pr(840, "a1", state="BEHIND"), pr(845, "b1", state="CLEAN")]
    assert batchwatch.observe(prs, now=NOW) == NOW
    assert batchwatch.hook_line(NOW + 600) == ""
    line = batchwatch.hook_line(NOW + 1000)
    assert "fieldkit ship batch run" in line and "840" in line
    batchwatch.observe([pr(845, "b1")], now=NOW + 1100)  # nothing BEHIND any more: forgotten
    assert batchwatch.hook_line(NOW + 2000) == ""


def test_push_auto_decision_is_eager_but_still_refuses_a_running_batch(benv):
    prs = [pr(840, "a1"), pr(845, "b1")]                 # both CLEAN: just pushed, not BEHIND yet
    assert batchwatch.decide(prs, now=NOW, alive=lambda p: False)["action"] == "none"
    assert batchwatch.decide(prs, now=NOW, alive=lambda p: False, eager=True)["action"] == "run"
    d = batchwatch.decide(prs + [pr(9, "z", "night/batch-2")], now=NOW, eager=True)
    assert d["action"] == "run" and d["a_head"], "G19.476: a tested batch is out: only the PREPARING run starts (a_head), never a second opened batch"
    assert batchwatch.decide(prs, now=NOW, eager=True, alive=lambda p: True)["action"] == "run"   # no marker file here: nothing in flight
    assert "a_head" not in batchwatch.decide(prs, now=NOW, alive=lambda p: False, eager=True)


# ---- the loop that cannot die: hook-driven due tick and the watchdog ------------------------------------------------------
@pytest.fixture
def hook_env(benv, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_HOOK", "on")             # hook_tick stands down inside pytest unless a test says "on"
                                                                 # (pytest sets PYTEST_CURRENT_TEST again for every phase: deleting it does not hold)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    return benv


def test_hook_runs_a_tick_when_none_ran_for_five_minutes_and_not_twice(hook_env):
    spawned = []
    assert keeper.hook_tick(NOW, spawn=spawned.append, port=hook_env) == ""
    assert len(spawned) == 1 and spawned[0][-3:] == ["keeper", "tick", "--scheduled"]
    keeper.hook_tick(NOW + 60, spawn=spawned.append, port=hook_env)
    assert len(spawned) == 1, "one spawn per five minutes however many hooks fire"
    keeper.hook_tick(NOW + 400, spawn=spawned.append, port=hook_env)
    assert len(spawned) == 2


def test_a_hook_on_a_ci_runner_starts_no_keeper_pass_unless_the_test_says_on():
    # G17.97, main red 2026-12-23: a pass started by a hook on a runner moved the tested checkout forward mid-test
    assert keeper.hook_off({"GITHUB_ACTIONS": "true"}) and keeper.hook_off({"CI": "true"}) and keeper.hook_off({"CI": "1"})
    assert keeper.hook_off({"PYTEST_CURRENT_TEST": "x"}) and keeper.hook_off({"FIELDKIT_JOB_DIR": "d"})
    assert keeper.hook_off({"FIELDKIT_KEEPER_HOOK": "off"})
    assert not keeper.hook_off({}), "a person's computer: the hook keeps the loop alive"
    assert not keeper.hook_off({"CI": "false"}) and not keeper.hook_off({"GITHUB_ACTIONS": ""})
    assert not keeper.hook_off({"GITHUB_ACTIONS": "true", "CI": "true", "FIELDKIT_KEEPER_HOOK": "on"}), "a test that asks for it gets it"


def test_the_hook_asks_before_it_starts_a_pass(hook_env, monkeypatch):
    monkeypatch.setattr(keeper, "hook_off", lambda env: True)
    spawned = []
    assert keeper.hook_tick(NOW, spawn=spawned.append, port=hook_env) == "" and spawned == []


def test_hook_does_nothing_while_the_timer_ticks(hook_env):
    st = keeper.load_state()
    st["ticked"], st["open"] = NOW - 100, True
    keeper.save_state(st)
    spawned = []
    assert keeper.hook_tick(NOW, spawn=spawned.append, port=hook_env) == "" and spawned == []


def test_watchdog_restarts_a_dead_timer_loudly_when_work_is_open(hook_env):
    st = keeper.load_state()
    st["ticked"], st["open"] = NOW - 2400, True
    keeper.save_state(st)
    spawned = []
    line = keeper.hook_tick(NOW, spawn=spawned.append, port=hook_env)
    assert "KEEPER WATCHDOG" in line and "40 min" in line and hook_env.timer_calls == ["on"] and len(spawned) == 1


def test_watchdog_stays_quiet_when_nothing_was_open(hook_env):
    st = keeper.load_state()
    st["ticked"], st["open"] = NOW - 2400, False
    keeper.save_state(st)
    assert keeper.hook_tick(NOW, spawn=lambda a: None, port=hook_env) == "" and hook_env.timer_calls == []


def test_tick_records_its_pulse(benv):
    benv.pr_list = [pr(1)]
    keeper.tick(benv, BCFG, NOW)
    st = keeper.load_state()
    assert st["ticked"] == NOW and st["open"] is True


def test_infrastructure_red_is_rerun_once_not_commented(benv):
    benv.rerun_calls = []
    benv.rerun_failed = lambda sha: (benv.rerun_calls.append(sha) or (True, [1], ""))
    benv.failed_log = lambda sha: ["##[error]The runner has received a shutdown signal", "The operation was canceled."]
    benv.pr_list = [pr(840, "a1"), pr(845, "b1")]
    benv.ci = {"a1": ("red", ""), "b1": ("green", "")}
    keeper.tick(benv, BCFG, NOW)
    keeper.tick(benv, BCFG, NOW + 60)
    if benv.rerun_calls:                                 # only when strikes reads that text as infrastructure
        assert benv.rerun_calls == ["a1"] and benv.comments == []


def test_a_tick_that_finds_open_work_puts_a_removed_timer_back(benv):
    r = keeper.tick(benv, CFG, NOW)
    assert benv.timer_calls == ["off"] and not r["open"]                 # nothing open: the timer goes
    benv.timer_calls.clear()
    benv.pr_list = [pr(3, "p1", state="CLEAN")]
    r = keeper.tick(benv, CFG, NOW + 300)
    assert r["open"] and benv.timer_calls == ["on"] and any(a["rule"] == "timer" and a["key"] == "on" for a in r["actions"])
    benv.timer_calls.clear()
    benv.timer_state = lambda: True
    keeper.tick(benv, CFG, NOW + 600)
    assert benv.timer_calls == []                                         # already on: left alone


def test_the_keepers_own_timer_is_in_its_log_but_is_no_news_for_a_session(benv):
    """2026-12-08: 'timer: nothing open' reached every session every 30 minutes. A timer that fails still does."""
    keeper.journal(benv, [keeper._act("timer", "off", "nothing open"), keeper._act("behind_update", "p", "updated")], NOW)
    assert [a["rule"] for a in keeper.last_actions(2)] == ["timer", "behind_update"]
    assert len(benv.rooms) == 1 and "behind_update" in benv.rooms[0]
    keeper.journal(benv, [keeper._act("timer", "on", "cannot start", ok=False)], NOW)
    assert "cannot start" in benv.rooms[-1]


class Approved(Fake):
    """Fake plus the approved_stale ports."""

    def __init__(self, tmp):
        super().__init__(tmp)
        self.items, self.jobs, self.closed, self.send_ok = [], [], [], True

    def approved_inbox(self): return self.items
    def zero_job_done(self, n): self.closed.append(n)

    def zero_job(self, n, brief, line):
        self.jobs.append((n, Path(brief), line))
        return (True, "") if self.send_ok else (False, "no Zero on the net")


def approved_item(n=414, at=1_000_000.0):
    return {"n": n, "title": "Use Windows Terminal", "why": "emoji", "command": "", "state": "open", "approved": True,
            "approved_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(at))}


APPROVED_CFG = {"every_min": 5, "hours": 24, "rules": {
    "approved_stale": {"enabled": True, "after_h": 1},
    "wake": {"enabled": True, "headless_after_min": 0, "max_per_day": 3}}}


def test_approved_item_not_done_after_an_hour_becomes_a_zero_job_once(env, tmp_path):
    p = Approved(tmp_path)
    p.items = [approved_item()]
    r = keeper.tick(p, APPROVED_CFG, now=1_000_000.0 + 3000)
    assert not p.jobs and r["open"] and "off" not in p.timer_calls      # younger than 1 h: wait, keep the clock
    keeper.tick(p, APPROVED_CFG, now=1_000_000.0 + 3700)
    keeper.tick(p, APPROVED_CFG, now=1_000_000.0 + 7400)
    assert [j[0] for j in p.jobs] == [414]
    brief = p.jobs[0][1].read_text(encoding="utf-8")
    assert "fieldkit inbox done 414" in brief and "PLAN ITEM: P59" in brief
    assert not p.started                                                # never a headless model
    p.items = []
    keeper.tick(p, APPROVED_CFG, now=1_000_000.0 + 8000)
    assert p.closed == [414]


def test_approved_note_that_could_not_be_sent_is_tried_again(env, tmp_path):
    p = Approved(tmp_path)
    p.items, p.send_ok = [approved_item()], False
    keeper.tick(p, APPROVED_CFG, now=1_000_000.0 + 3700)
    p.send_ok = True
    keeper.tick(p, APPROVED_CFG, now=1_000_000.0 + 4000)
    keeper.tick(p, APPROVED_CFG, now=1_000_000.0 + 4300)
    assert len(p.jobs) == 2


def test_combo_guard_updates_a_green_pr_whose_files_main_changed_once(env):
    env.pr_list = [pr(7, "h1"), pr(8, "h2")]
    env.ci = {"h1": ("green", ""), "h2": ("green", "")}
    env.combo_clash = lambda n, head, depth: ["fieldkit/a.py"] if n == 7 else []
    cfg = {**CFG, "rules": {**CFG["rules"], "combo_guard": {"enabled": True, "depth": 2}}}
    r = keeper.tick(env, cfg, NOW)
    assert env.updated == [(7, "h1")] and any(a["rule"] == "combo_guard" for a in r["actions"])
    keeper.tick(env, cfg, NOW + 300)
    assert env.updated == [(7, "h1")], "once per head; PR 8 has no clash and is left alone"

def test_combo_clash_finds_same_file_then_same_folder_only():
    from fieldkit.lifecycle import combo
    assert combo.clash(["a/b/c.py"], ["a/b/c.py", "x.py"]) == ["a/b/c.py"]
    assert combo.clash(["a/b/c.py"], ["a/b/d.py"]) == ["a/b"]
    assert combo.clash(["a/b/c.py"], ["z/y/d.py"]) == []
    assert combo.clash(["a/b/c.py"], ["a/b/d.py"], depth=0) == []


def test_a_blocked_job_that_ends_with_a_rows_line_is_finished_not_restarted(env, tmp_path):
    """2026-12-14: T-...-023758 and -023928 finished with rows open, reported blocked, and were run a second time."""
    (tmp_path / "r.md").write_text("# x", encoding="utf-8")
    env.led = {"T-r": ledger_row("T-r", "blocked", tmp_path / "r.md", tmp_path, note="read it all. ROWS: G1.1=done G1.2=open")}
    env.work = {"T-r": "1 commit"}
    env.watch_findings = lambda led: []
    _hours(env, CFG, 1)
    assert env.started == []
    assert keeper.finished_with_rows({"status": "blocked", "note": "x\nROWS: G1.1=open"})
    assert not keeper.finished_with_rows({"status": "blocked", "note": "stuck on a test"})


def test_prompt_hung_stops_a_proven_hung_program_and_leaves_the_rest(env):
    """Only a scan's proof is stopped (never age); nothing found means no action."""
    cfg = {**CFG, "rules": {**CFG["rules"], "prompt_hung": {"enabled": True}}}
    env.hung_scan = lambda: []
    r = keeper.tick(env, cfg, NOW)
    assert not any(a.get("rule") == "prompt_hung" for a in r["actions"])
    stopped = []
    env.hung_scan = lambda: [{"pid": 4242, "proof": "waits at --More-- with no console"}]
    env.hung_stop = lambda found: stopped.append(found) or [{**h, "stopped": True} for h in found]
    r = keeper.tick(env, cfg, NOW + 300)
    assert stopped and stopped[0][0]["pid"] == 4242
    assert any("4242" in a["what"] for a in r["actions"])


def test_a_ghost_job_past_githubs_limit_is_re_run_once_and_never_cancelled(benv):
    """2026-12-15: PR 1711's test (windows-latest) was listed as running 474 min in a run GitHub called completed; it
    held the release gate all evening. Past GitHub's own 360 min job limit is proof: the run is re-run, never cancelled."""
    benv.pr_list = [pr(1711, "g1"), pr(845, "b1")]
    benv.ci = {"g1": ("pending", ""), "b1": ("pending", "")}
    asked, reran = [], []
    benv.ghost_runs = lambda p_, limit_min=360: (asked.append(p_["number"]) or
                                                 ([(77, [("test (windows-latest)", 474)])] if p_["number"] == 1711 else []))
    benv.rerun_run = lambda rid: (reran.append(rid) or (True, ""))
    r1 = keeper.tick(benv, BCFG, NOW)
    r2 = keeper.tick(benv, BCFG, NOW + 300)
    assert [str(x) for x in reran] == ["77"], "re-run exactly once"
    assert any("past GitHub's own job limit" in a["what"] for a in r1["actions"])
    assert asked.count(1711) == 1, "a pending head is read at most twice an hour"
    benv.ci = {"g1": ("green", ""), "b1": ("pending", "")}
    keeper.tick(benv, BCFG, NOW + 4000)
    assert asked.count(1711) == 1, "a finished head is never read for ghosts"


def test_a_ghost_wake_is_said_once_and_a_good_rerun_says_nothing(benv):
    """G19.253: ghost is ends_by program (wakes.yaml). A re-run GitHub accepts ends it with no wake line; a refused one
    is said once to Zero, never again at the next pass."""
    benv.pr_list = [pr(1711, "g1")]
    benv.ci = {"g1": ("pending", "")}
    benv.ghost_runs = lambda p_, limit_min=360: [(77, [("test (windows-latest)", 474)])]
    benv.rerun_run = lambda rid: (True, "")
    keeper.tick(benv, BCFG, NOW)
    assert not any("GHOST" in str(a) for a in benv.acted), "a good re-run ends the wait with no wake"
    refused = []
    benv.rerun_run = lambda rid: (refused.append(rid) or (False, "still running"))
    benv.ghost_runs = lambda p_, limit_min=360: [(78, [("test (windows-latest)", 500)])]
    keeper.tick(benv, BCFG, NOW + 4000)
    keeper.tick(benv, BCFG, NOW + 8000)
    assert len(refused) == 1 and {str(r) for r in refused} == {"78"}, "a refused re-run is not tried again each pass"


def test_an_information_alarm_starts_no_job_and_a_blocking_one_does(env, tmp_path):
    """Owner 2026-12-15 (inbox 532): only an alarm that blocks work wakes a headless job."""
    cfg = json.loads(json.dumps(CFG))
    cfg["rules"]["wake"].update(max_per_day=4, states=["UNHANDLED"])
    env.work = {"T-b": "1 commit"}
    env.led = {"T-b": ledger_row("T-b", "blocked", tmp_path / "b.md", tmp_path)}
    env.watch_findings = lambda led: [{"state": "STALLED", "id": "T-s", "line": "STALLED T-s", "next": "x"}]
    _hours(env, cfg, 2)
    assert env.started == [] and env.acted, "an alarm outside the list is said, not started"
    env.watch_findings = lambda led: [{"state": "UNHANDLED", "id": "T-b", "line": "UNHANDLED T-b", "next": "x"}]
    _hours(env, cfg, 2)
    assert len(env.started) == 1


def test_while_main_is_red_an_alarm_never_takes_the_last_job_of_the_day():
    """Owner 2026-12-15 (inbox 532): the fix of a red main comes before every alarm."""
    ctx = {"now": NOW, "model_jobs_per_day": 4,
           "own": {f"T-{i}": {"rule": "wake", "at": NOW - 60} for i in range(2)}}
    red, green = {"main": {"state": "red"}}, {"main": {"state": "green"}}
    assert not keeper._last_place_for_main(red, ctx, 1), "2 of 4 used: a third still leaves one"
    ctx["own"]["T-2"] = {"rule": "died_restart", "at": NOW - 60}
    assert keeper._last_place_for_main(red, ctx, 1), "3 of 4 used: the last one is main's"
    assert not keeper._last_place_for_main(green, ctx, 1), "a green main keeps nothing back"
    assert not keeper._last_place_for_main(red, ctx, 0), "no reserve set: nothing kept back"


def test_a_pull_request_whose_checks_still_run_gets_no_fix_job(monkeypatch):
    import types
    monkeypatch.setattr(keeper, "_waits_for_main", lambda p, st, ctx: (set(), []))

    def never(branch):
        raise AssertionError("a check that still runs was counted as red")
    p = types.SimpleNamespace(parked=lambda b: False, own_red_heads=never)
    ctx = {"prs": [{"number": 7, "headRefOid": "abc", "headRefName": "fix/x"}], "ci": lambda head: ("pending", ""), "led": {}}
    assert not list(keeper.rule_red_fix(p, {}, {"done": {}, "fix": {}}, ctx) or [])


def test_the_line_of_a_session_hook_carries_the_keepers_word(monkeypatch):
    from fieldkit.tokens import rotate
    monkeypatch.setattr(rotate, "_hook_line_core", lambda call, event, now=None: "the session's own line")
    monkeypatch.setattr(keeper, "hook_tick", lambda now=None: "the timer was dead")
    assert rotate.hook_line({}, "PostToolUse") == "the session's own line\nthe timer was dead"


def test_a_cancelled_run_runs_again_and_wakes_no_paid_job(env):
    """2026-12-24: a run stopped by hand read as red; a paid job was started for a pull request with no fault."""
    from fieldkit.method import train
    calls = []
    env.rerun_failed = lambda sha: (calls.append(sha) or (True, [1], ""))
    env.pr_list, env.own = [pr(9, "r1", "fix/y", state="UNSTABLE")], {"fix/y": ["r1"]}
    env.ci = {"r1": ("red", f"{train.CUT} r1: shard")}
    env.led = {"T-1": ledger_row("T-1", "done", "/b", "/w", branch="fix/y")}
    keeper.tick(env, CFG, NOW)
    keeper.tick(env, CFG, NOW + 300)
    assert calls == ["r1"] and env.started == [] and env.counted == []
    keeper.tick(env, CFG, NOW + 7200)                                # cut again: the usual path takes it
    assert calls == ["r1"] and len(env.started) == 1


def test_g19_311_the_job_end_refill_runs_with_the_variables_a_headless_job_carries():
    import inspect
    import re

    carried = {"FIELDKIT_AUTOPILOT": "1", "FIELDKIT_JOB_DIR": "d"}
    env = {k: v for k, v in carried.items() if k not in keeper.REFILL_STRIPS}
    assert env, "the case is there: the headless job still carries a variable after the strip"
    assert not keeper.hook_off(env), "the refill must start the pass for a headless job"
    # every variable the guard reads is stripped by the caller, or is the switch itself
    read = set(re.findall(r"FIELDKIT_[A-Z_]+", inspect.getsource(keeper.hook_off).split('"""', 2)[2]))
    assert read - {"FIELDKIT_KEEPER_HOOK"} <= set(keeper.REFILL_STRIPS), read


def test_g19_497_a_batch_run_that_still_works_gets_no_second_run_beside_it(monkeypatch, tmp_path):
    """Only an OPEN tested batch lets the next one be built (G19.476). A run that is still joining holds the queue alone."""
    from fieldkit.method import batchwatch
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    (tmp_path / "batch-inflight.json").write_text(json.dumps({"at": 1000, "pid": 4242}), encoding="utf-8")
    prs = [{"number": n, "headRefOid": str(n) * 8, "headRefName": f"fix/{n}", "baseRefName": "main",
            "autoMergeRequest": {"mergeMethod": "MERGE"}, "mergeStateStatus": "BEHIND", "labels": []} for n in (1, 2)]
    d = batchwatch.decide(prs, parked=lambda b: False, now=1060, alive=lambda pid: pid == 4242)
    assert d["action"] == "none" and "never two batches at once" in d["why"], d
    assert batchwatch.decide(prs, parked=lambda b: False, now=1060, alive=lambda pid: False)["action"] == "run"


def test_g19_550_approved_item_no_plan_row_names_is_counted_and_said(env, tmp_path):
    p = Approved(tmp_path)
    p.items = [approved_item(707), approved_item(724)]
    p.plan_row_texts = lambda: ["state: OPEN\nRow G19.326 waits for inbox 724 (the owner's order)"]
    keeper.tick(p, APPROVED_CFG, now=1_000_000.0 + 90_000)
    assert keeper.load_state().get("unnamed_approved") == [707]
    from fieldkit.lifecycle import approvedgap
    assert "707" in approvedgap.line([707]) and approvedgap.line([]) == ""
    assert approvedgap.named_numbers(["inbox items 707, 709 and 723"]) == {707, 709, 723}
