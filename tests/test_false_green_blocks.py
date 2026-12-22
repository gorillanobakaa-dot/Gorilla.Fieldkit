"""G17.56: checks that said 'fine' without looking, and stops with no way on. Each test fails on the old code."""
import json
import os
import time
from types import SimpleNamespace

import yaml

from fieldkit.lifecycle import choice, finishgate, hidden, idle, onestart, smallbrief, taskstop, tasks, timers, tune


def _live(stdout, rc=0):
    rows = [{"agent": "a", "installed": True, "path": "a.exe"}]
    data = {"live_prompt": "Reply OK.", "agents": {"a": {"run_cmd": ["-p", "{prompt}"]}}}
    return choice.live_run(rows=rows, data=data, now=1,
                           run=lambda argv, **kw: SimpleNamespace(returncode=rc, stdout=stdout, stderr=""))["a"]["result"]


def test_live_check_needs_the_word_ok_not_the_letters(tmp_path, monkeypatch):      # B020-11
    monkeypatch.setattr(choice, "_state", lambda n: tmp_path / n)
    assert _live("TOKEN EXPIRED, please log in") == "FAIL"
    assert _live("the key is BROKEN") == "FAIL"
    assert _live("OK.") == "PASS"


def test_login_check_reads_text_output_by_its_exit_code(monkeypatch):               # B022-17
    monkeypatch.setattr(onestart.shutil, "which", lambda n: "claude")
    for rc, want in ((0, True), (1, False)):
        monkeypatch.setattr(onestart.fkproc, "run", lambda *a, rc=rc, **k: SimpleNamespace(returncode=rc, stdout="Not JSON\n"))
        assert onestart.claude_cli_login() is want


def _x():
    return {"idle_days": 3, "why": ["1) a"], "age_days": 4, "state": "idle"}


def test_report_says_when_the_tool_call_count_is_only_the_tail(tmp_path):           # B021-23
    f = tmp_path / "t.jsonl"
    line = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use"}]}}) + "\n"
    f.write_text(line * 40, encoding="utf-8")
    facts = hidden.tail_facts(str(f), nbytes=500)
    assert facts["cut"] is True
    assert "whole total is higher" in hidden.sitrep_text(_x(), facts)
    assert "whole total is higher" not in hidden.sitrep_text(_x(), hidden.tail_facts(str(f)))


def test_idle_report_says_not_verified_when_gh_failed():                            # B021-19
    r = idle.report([], [], [], prs_error="OSError: no gh")
    assert any("NOT VERIFIED" in x for x in idle.lines(r))
    assert not any("NOT VERIFIED" in x for x in idle.lines(idle.report([], [], [])))


def test_a_fixed_timer_row_may_not_still_name_a_time(tmp_path):                     # B024-21, B024-22
    root = tmp_path / "fieldkit"
    root.mkdir()
    row = {"where": "x.py:f", "acts_on": "runs", "trigger": "queued over 30 min", "basis": "fixed",
           "reason": "it is fixed now by proof only"}
    inv = tmp_path / "inv.yaml"
    inv.write_text(yaml.safe_dump({"timers": [row]}), encoding="utf-8")
    assert any("still names a time" in x for x in timers.check(root, inv))
    inv.write_text(yaml.safe_dump({"timers": [dict(row, trigger="a queued run is never listed")]}), encoding="utf-8")
    assert timers.check(root, inv) == []


def test_windows_stop_reports_a_process_that_is_still_alive():                      # B024-23
    fake = SimpleNamespace(platform="win32")
    old = taskstop.sys
    taskstop.sys = fake
    try:
        r = taskstop.stop({"pid": 4242}, alive=lambda p: True, sleep=lambda s: None, run=lambda *a, **k: None)
        assert r["left"] == [4242]
        r = taskstop.stop({"pid": 4242}, alive=lambda p: False, sleep=lambda s: None, run=lambda *a, **k: None)
        assert r["left"] == []
    finally:
        taskstop.sys = old


def _t(brief, title="Same title"):
    return {"T1": {"status": "started", "hash": "old", "title": title, "brief": str(brief), "on": "peer",
                   "at": time.strftime("%Y-%m-%d %H:%M:%S"), "wall": 0}}


def test_two_briefs_with_one_title_are_two_jobs(tmp_path):                          # B024-15
    a, b = tmp_path / "a.md", tmp_path / "b.md"
    assert tasks.running_twin("new", "Same title", tasks=_t(a), brief=b) is None
    assert tasks.running_twin("new", "Same title", tasks=_t(a), brief=a)
    assert tasks.running_twin("new", "Same title", tasks=_t(a))                     # no file known: the title stands


def test_an_edited_brief_is_not_a_finished_job(tmp_path):                           # B024-14
    b = tmp_path / "b.md"
    b.write_text("one", encoding="utf-8")
    done = {"T1": {"status": "done", "hash": "old", "brief": str(b.resolve()), "at": time.strftime("%Y-%m-%d %H:%M:%S")}}
    assert tasks.finished_twin("new", b, tasks=done)                                # unchanged since the job began
    later = time.time() + 600
    os.utime(b, (later, later))
    assert tasks.finished_twin("new", b, tasks=done) is None                        # edited after: new work


def test_sessions_sweep_exits_3_for_findings_not_1(monkeypatch):                    # B020-12
    from fieldkit import lifecycle
    from fieldkit.lifecycle import sweep
    monkeypatch.setattr(sweep, "sweep", lambda **k: [])
    monkeypatch.setattr(sweep, "totals", lambda rows: {"finished": 2})
    monkeypatch.setattr(sweep, "summary", lambda rows: "x")
    monkeypatch.setattr(sweep, "opus_lines", lambda rows: [])
    assert lifecycle.main(["sweep"]) == 3


def test_a_broken_check_cannot_trap_a_stop(monkeypatch):                            # B020-15
    monkeypatch.setattr(finishgate, "REASONS", [("x", "fieldkit.no_such_module", "f")])
    assert finishgate.reasons("s1") and finishgate.refusal("s1", "archive")         # archive still fails closed
    assert finishgate.reasons("s1", "stop") == [] and finishgate.refusal("s1", "stop") is None


def test_a_line_that_forbids_pushing_is_not_a_push_step():                          # B023-24
    ok = "IF REFUSED: copy the refusal and go on.\n"
    assert not [m for s, m in smallbrief.check("1. Never push to main.\n" + ok) if "push" in m]
    assert not [m for s, m in smallbrief.check("- Do not push with git directly.\n" + ok) if "push" in m]
    assert [m for s, m in smallbrief.check("1. Then push the branch.\n" + ok) if "push" in m]


def test_launch_tune_says_it_waits():                                               # B024-01
    assert "never blocks the launch" not in tune.prepare_for_launch.__doc__
    assert "WAIT" in tune.prepare_for_launch.__doc__


def test_session_choice_text_matches_the_code():                                    # B023-22
    from fieldkit.lifecycle import session_choice
    assert "blocks the launch until the owner has been asked" not in session_choice.__doc__
    assert "asks NOBODY" in session_choice.__doc__


def test_governor_poll_is_a_quarter_second(tmp_path):                               # B007-10
    from fieldkit.thermal import keeper
    sleeps, clock = [], [0.0]

    def sleep(s):
        sleeps.append(s)
        clock[0] += s
    r = keeper.ensure(tmp_path, start=lambda: 1, sleep=sleep, now=lambda: clock[0], alive=lambda p: False, wait_s=2)
    assert r["state"] == "down" and sleeps and max(sleeps) <= 0.25


def test_a_kpi_pass_that_still_runs_is_not_started_again(tmp_path, monkeypatch):    # B018-07
    from fieldkit.github import kpi
    monkeypatch.setattr(kpi, "home", lambda: tmp_path)
    cfg = {"every_min": 15}
    assert kpi.keeper_due(cfg, time.time() + 10 ** 6)                               # nothing runs: due
    (tmp_path / "pass.lock").write_text(str(os.getpid()), encoding="ascii")
    assert not kpi.keeper_due(cfg, time.time() + 10 ** 6)                           # its process is alive: never twice
    (tmp_path / "pass.lock").write_text("99999999", encoding="ascii")
    assert kpi.keeper_due(cfg, time.time() + 10 ** 6)                               # gone: proof, due again


def test_a_quiet_owner_gets_the_order_not_a_second_worker(tmp_path, monkeypatch):   # B023-21
    from fieldkit.lifecycle import keeper, prwake
    d = tmp_path / "dispatch" / "o__r"
    d.mkdir(parents=True)
    monkeypatch.setattr(prwake, "_ledger_dir", lambda: tmp_path / "dispatch")
    _ctx = lambda: {"now": 1.8e9, "dry": False, "retry": [], "own": {}, "model_jobs_per_day": 4, "led": {}}  # noqa: E731

    class WakePorts:
        def __init__(self, warm=True):
            self.is_warm = warm

        def owner_of(self, pr):
            return "claude:own11111@pc", "own11111-full"

        def warm(self, sid, warm_s, now):
            return self.is_warm

        def send(self, to, text):
            pass

        def zero(self):
            return "claude:zero0000@pc"

    def _journal(d, **row):
        with open(d / "journal.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    monkeypatch.setattr(keeper, "_brief_dir", lambda: tmp_path)
    prwake.rule_pr_events(None, {}, {}, _ctx(), ports=WakePorts())
    _journal(d, kind="sent-back", pr=8, why="red alone", at="2026-12-11T06:00:00Z")
    started = []

    class P:
        def start(self, brief, **kw):
            started.append(brief)
            return {"id": "T-1", "status": "started"}

    class Quiet(WakePorts):
        def owner_gone(self, station, sid):
            return False
    prwake.rule_pr_events(P(), {}, {}, _ctx(), ports=Quiet(warm=False))
    assert started == []


def test_the_windows_monitor_never_writes_the_power_plan(tmp_path, monkeypatch):    # B007-07
    from fieldkit.thermal import governor, profiles
    calls = []
    monkeypatch.setattr(governor, "can_cap", lambda: (True, "powercfg"))
    monkeypatch.setattr(governor, "set_cap", lambda pct: calls.append(pct))
    monkeypatch.setattr(profiles, "_dir", lambda: tmp_path)
    monkeypatch.setattr(profiles, "sys", SimpleNamespace(platform="win32", executable="py"))
    said = []
    profiles.monitor(sensor=lambda: 50.0, say=lambda *a: None, ticks=0, report=said.append)
    assert calls == [] and any("never written" in s for s in said)
