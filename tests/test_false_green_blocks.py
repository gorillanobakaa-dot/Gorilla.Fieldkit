"""G17.56: checks that said 'fine' without looking, and stops with no way on. Each test fails on the old code."""
import json
import os
import socket
import time
from types import SimpleNamespace

import yaml

from fieldkit.lifecycle import choice, hidden, idle, onestart, smallbrief, taskstop, tasks, timers, tune

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")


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


def test_windows_stop_reports_a_process_that_is_still_alive(tmp_path, monkeypatch):                      # B024-23
    from fieldkit.lifecycle import jobadapters
    fake = SimpleNamespace(platform="win32")
    old = taskstop.sys
    taskstop.sys = fake
    try:
        r = taskstop.stop({"pid": 4242}, alive=lambda p: True, sleep=lambda s: None, kill_tree=lambda *a, **k: None)
        assert r["left"] == [4242]
        r = taskstop.stop({"pid": 4242}, alive=lambda p: False, sleep=lambda s: None, kill_tree=lambda *a, **k: None)
        assert r["left"] == [] and r["note"] == ""
        # the PID is gone, but a worker that left its tree still works in the worktree; the caller itself never counts
        wt = str(tmp_path / "wt")
        rows = [{"pid": 77, "ppid": 1, "cwd": os.path.join(wt, "sub")}, {"pid": 78, "ppid": 1, "cwd": str(tmp_path)},
                {"pid": os.getpid(), "ppid": 79, "cwd": wt}, {"pid": 79, "ppid": 0, "cwd": wt}]
        go = dict(alive=lambda p: False, sleep=lambda s: None, kill_tree=lambda *a, **k: None)
        assert taskstop.stop({"pid": 4242, "worktree": wt}, rows=rows, **go)["left"] == [77]

        def no_list():
            raise OSError("no access")
        monkeypatch.setattr(jobadapters, "procs", no_list)
        assert "not verified" in taskstop.stop({"pid": 4242, "worktree": wt}, **go)["note"]
    finally:
        taskstop.sys = old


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


def test_a_line_that_forbids_pushing_is_not_a_push_step():                          # B023-24
    ok = "IF REFUSED: copy the refusal and go on.\n"
    assert not [m for s, m in smallbrief.check("1. Never push to main.\n" + ok) if "push" in m]
    assert not [m for s, m in smallbrief.check("- Do not push with git directly.\n" + ok) if "push" in m]
    assert not [m for s, m in smallbrief.check("- Never run `git push`.\n" + ok) if "push" in m]
    assert not [m for s, m in smallbrief.check("- Do not commit and push here.\n" + ok) if "push" in m]
    for step in ("Then push the branch.","Do not wait, then push the branch now.", "Never push to main, then push the branch."):
        assert [m for s, m in smallbrief.check(f"1. {step}\n" + ok) if "push" in m], step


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
    r = keeper.ensure(tmp_path, start=lambda: 1, sleep=sleep, now=lambda: clock[0], alive=lambda p: True, wait_s=2)
    assert r["state"] == "down" and sleeps and max(sleeps) <= 0.25
    sleeps.clear()                                                                  # its process ended: no 25 s wait
    r = keeper.ensure(tmp_path, start=lambda: 1, sleep=sleep, now=lambda: clock[0], alive=lambda p: False, wait_s=25)
    assert r["state"] == "down" and len(sleeps) == 1 and "ended before" in r["error"]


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


def test_endex_says_when_the_stop_left_a_process(monkeypatch):                      # B024-23: its caller
    from fieldkit.lifecycle import brevity
    job = {"id": "T-1", "title": "x", "task": {"id": "T-1", "status": "started", "pid": 5}}
    monkeypatch.setattr(brevity, "rows_for", lambda *a: [job])
    monkeypatch.setattr(brevity, "proof", lambda *a: ([], []))
    monkeypatch.setattr(brevity, "decide", lambda *a: "ARCHIVE")
    monkeypatch.setattr(brevity, "write_record", lambda *a: None)
    r = brevity.endex("T-1", board={}, stopper=lambda t: {"left": [77], "note": ""})[0]
    assert r["decision"] == "NOT FULLY STOPPED" and "PID 77" in r["do"]
    r = brevity.endex("T-1", board={}, stopper=lambda t: {"left": [], "note": "not verified: x"})[0]
    assert r["decision"] == "STOPPED" and "not verified" in r["do"]


def test_a_far_lease_is_freed_by_the_jobs_own_record_never_by_silence(tmp_path, monkeypatch):     # B021-28
    from fieldkit.lifecycle import joblease
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path))
    now = time.time()
    old = now - 20 * 86400
    rec = {"job": "T-1", "pid": 7, "host": "OTHER-PC", "since": old, "beat": old, "wall": 0}
    led = {}
    monkeypatch.setattr(tasks, "ledger", lambda: led)
    assert joblease.live(rec, now)[0]                                               # silent for days: still held
    assert "fieldkit task report T-1 --status failed" in joblease.refusal(rec, "silent")          # and the way on is named
    led["T-1"] = {"status": "started"}
    assert joblease.live(rec, now)[0]
    led["T-1"] = {"status": "failed"}
    assert not joblease.live(rec, now)[0]                                           # its record says it ended
    assert joblease.live(dict(rec, beat=now), now)[0]                               # reported, but it still works: held


def test_a_lease_of_many_days_is_not_pruned_while_it_is_held(tmp_path, monkeypatch):               # B021-28
    from fieldkit.lifecycle import joblease
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path))
    now = time.time()
    old = now - 20 * 86400
    for job, more in (("T-far", {"host": "OTHER-PC"}), ("T-over", {"host": socket.gethostname(), "released": old})):
        joblease._path(job).write_text(json.dumps(dict({"job": job, "pid": 7, "since": old, "beat": old}, **more)),
                                       encoding="utf-8")
    joblease._prune(now)
    assert joblease.read("T-far") and joblease.read("T-over") is None


def test_the_next_order_reads_the_master_plan_and_no_retired_list(tmp_path):        # B022-15
    from fieldkit.lifecycle import nextorder
    assert nextorder.policy()["plans"] == ["master"]
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (tmp_path / "docs" / "P53-ACTION-PLAN.md").write_text(
        "| Step | What | State |\n|---|---|---|\n| A1 | old name | TODO |\n| A2 | done since | TODO |\n", encoding="utf-8")
    (rows / "A2.md").write_text("---\nstate: DONE (PR #1)\n---\nx\n", encoding="utf-8")
    (rows / "B1.md").write_text("---\nstate: OPEN\nplan: plain words\nalias: A1\n---\nthe work\n", encoding="utf-8")
    got = nextorder.plan_rows(nextorder.Ports(cwd=str(tmp_path)).plan_text("master"))
    assert [(i, s) for i, _, s in got] == [("A2", "DONE (PR #1)"), ("B1", "OPEN")]  # A1 is B1's other name
    assert nextorder.free_row(got, set(), {}, [])[0] == "B1"


def test_the_keeper_says_when_the_open_pr_list_was_cut(tmp_path, monkeypatch):      # B021-04
    from fieldkit.lifecycle import keeper
    asked = []

    class G:
        slug = "o/r"

        def _json(self, *a):
            asked.append(a)
            return []
    p = keeper.Ports.__new__(keeper.Ports)
    p._gh = G()
    p.prs()
    assert int(asked[0][asked[0].index("--limit") + 1]) == keeper.Ports.PRS_MAX >= 1000
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "is_open", lambda *a: False)
    monkeypatch.setattr(keeper, "RULES", {})

    class P:
        PRS_MAX = 2

        def __init__(self, n):
            self.n = n

        def __getattr__(self, name):
            return lambda *a, **k: []

        def ledger(self):
            return {}

        def prs(self):
            return [{"number": i} for i in range(self.n)]
    cfg = {"every_min": 5, "hours": 24, "rules": {}}
    for n, want in ((2, True), (1, False)):
        out = keeper.tick(P(n), cfg=cfg, now=time.time())
        assert any("cut at 2" in a["what"] for a in out["actions"]) is want


def test_a_job_with_another_title_is_not_a_twin_by_its_plan_row(tmp_path, monkeypatch):    # L09 / G18.31
    monkeypatch.setattr(tasks, "row_still_open", lambda plan, root=None: False)
    b = tmp_path / "b.md"
    b.write_text("repair PR 2353", encoding="utf-8")
    done = {"T1": {"status": "done", "hash": "old", "plan": "G11.45", "title": "[L15-WIN] G11.45 rules budget"}}
    assert tasks.finished_twin("new", b, "G11.45", tasks=done, title="[L15-WIN] G11.45 rules budget")
    assert tasks.finished_twin("new", b, "G11.45", tasks=done, title="[L15-WIN] Repair PR 2353 rules line endings") is None


def test_one_finished_repair_never_stops_the_next_decision_of_the_keeper(tmp_path, monkeypatch):
    """2026-12-24: "Repair PR 2878" finished at 00:16 under the row every keeper brief names. Four red requests were then
    refused as already done, pass after pass."""
    monkeypatch.setattr(tasks, "row_still_open", lambda plan, root=None: False)
    b = tmp_path / "b.md"
    b.write_text("PR 2900 is red", encoding="utf-8")
    ask = "[L15-WIN] Decide what only a model can: red-unproven:%d:abc, generated by the keeper"

    def twin(before, now):
        done = {"T1": {"status": "done", "hash": "old", "plan": "G11.44", "title": before}}
        return tasks.finished_twin("new", b, "G11.44", tasks=done, title=now)
    assert twin("[L15-WIN] Repair PR 2878 (fix/x): it conflicts with main", ask % 2900) is None
    assert twin(ask % 2919, ask % 2900) is None
    assert twin(ask % 2919, "[L15-WIN] Row G11.44") is None
    assert twin(ask % 2900, ask % 2900), "the same decision is asked once"


def test_every_repair_brief_of_the_keeper_is_a_job_of_its_own(tmp_path, monkeypatch):
    """2026-12-28 to 30: "Fix the red CI of PR 3135" finished on 24 December, and the red requests 4447, 4589, 4695 and
    4696 were refused as already done: the check knew a repair only by the word "repair". The titles come from the real
    brief makers, so a new wording of one of them fails here."""
    from fieldkit.lifecycle import jobcard, keeper
    from fieldkit.method import throughput
    monkeypatch.setattr(tasks, "row_still_open", lambda plan, root=None: False)
    b = tmp_path / "b.md"
    b.write_text("x", encoding="utf-8")

    def titles(n, head):
        pr = {"number": n, "headRefName": f"fix/x{n}", "headRefOid": head * 10}
        return [jobcard.plain_title(t)[0] for t in (
            keeper.fix_brief(pr, "G1.1", [], []), keeper.conflict_brief(pr, "G1.1"),
            throughput.brief("o/r", {"min": n, "queue": [n]}, "G1.1", "The merge train:"))]

    def twin(before, now):
        done = {"T1": {"status": "done", "hash": "old", "plan": "G1.1", "title": before}}
        return tasks.finished_twin("new", b, "G1.1", tasks=done, title=now)
    for before, now in zip(titles(3135, "aaaa"), titles(4696, "bbbb")):
        assert before and now and twin(before, now) is None, now
        assert twin(now, now), "the same repair is not started twice"
    assert twin(titles(7, "aaaa")[0], titles(7, "bbbb")[0]) is None, "red again on a newer head is new work"
