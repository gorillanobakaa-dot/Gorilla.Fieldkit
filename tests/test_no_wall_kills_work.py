"""No clock stops a job that works (owner 2026-12-22). A headless job had 120 minutes and was then stopped, working or not."""
import os
import time

from fieldkit.autopilot import budget, job, runbook
from fieldkit.lifecycle import joblease, jobpid, tasks
from fieldkit.method import mainred


def test_task_start_gives_a_job_no_time_limit():
    import inspect
    assert inspect.signature(tasks._start).parameters["wall"].default == 0
    text = tasks.runbook_text("T-1", "do it", ".", 0)
    assert "wall_minutes: 0" in text


def test_the_agent_run_gets_no_timeout_and_the_prompt_says_so(tmp_path):
    seen = {}

    def claude(prompt, **kw):
        seen.update(kw, prompt=prompt)
        return {"ok": True, "rc": 0, "seconds": 1, "result": {"subtype": "success", "result": "ok", "num_turns": 1}}
    out = job._run_job(tmp_path / "job", "BRIEF", str(tmp_path), budget={"wall_minutes": 0}, claude=claude,
                       say=lambda m: None, stop_file=tmp_path / "none")
    assert out["status"] == "done" and seen["timeout"] is None
    assert "no time limit" in seen["prompt"]
    job._run_job(tmp_path / "job2", "BRIEF", str(tmp_path), budget={"wall_minutes": 5}, claude=claude,
                 say=lambda m: None, stop_file=tmp_path / "none")
    assert seen["timeout"] == 300                                      # a limit somebody asked for still holds


def test_the_hook_never_calls_a_job_without_a_limit_exhausted(tmp_path):
    b = dict(budget.merge({"wall_minutes": 0}), started=time.time() - 30 * 86400)
    assert budget.shares(b, {})["wall"] == 0.0 and "no limit" in budget.describe(b, {})
    budget.start(tmp_path, budget.merge({"wall_minutes": 0}), now=time.time() - 30 * 86400)
    assert budget.hook_pre(tmp_path, "Bash", {"command": "make"}) is None


def test_an_autopilot_step_without_a_limit_has_no_deadline(tmp_path, monkeypatch):
    from fieldkit.core import contain
    got = {}

    class Out:
        rc, timed_out, leftovers, killed, why = 0, False, [], [], ""
    monkeypatch.setattr(contain, "run", lambda *a, **kw: got.update(kw) or Out())
    monkeypatch.setattr(runbook, "is_agent", lambda step: True)
    runbook._run_step({"id": "a", "run": "x", "budget": {"wall_minutes": 0}}, tmp_path / "l.log", lambda m: None)
    assert got["deadline_s"] is None


def test_a_job_that_runs_for_a_month_is_still_a_job():
    month = 30 * 24 * 60
    assert not tasks.past_wall({"wall": 0}, month)
    assert tasks.past_wall({"wall": 120}, 151) and not tasks.past_wall({"wall": 120}, 149)
    assert tasks.past_wall({}, 151)                                    # a record from before: the limit of its day
    at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 12 * 60 - 5))
    assert tasks.elapsed_cell({"at": at, "wall": 0}, time.time()) == "  ran 12 min"


def test_a_job_on_another_computer_stays_live_past_its_limit_until_it_reports():
    at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 10 * 60 * 60))
    far = {"id": "T-far", "status": "started", "on": "VAIO", "wall": 120, "at": at}
    assert tasks.is_live(far, time.time(), None)                       # 10 h old, limit 2 h: no clock ends it
    assert not tasks.is_live(dict(far, status="done"), time.time(), None)
    assert not tasks.is_live(dict(far, on=None), time.time(), None)    # no computer named: the old reading by age


def test_a_lease_without_a_limit_ends_with_its_process_not_with_the_clock():
    import socket
    now = time.time()
    rec = {"job": "T-1", "pid": os.getpid(), "host": socket.gethostname(), "since": now - 30 * 86400, "beat": now, "wall": 0,
           "born": jobpid.birth(os.getpid())}
    assert joblease.live(rec, now)[0]
    other = dict(rec, born=dict(rec["born"], create_time=rec["born"]["create_time"] - 99999))
    ok, why = joblease.live(other, now)
    assert not ok and "another program" in why
    assert not joblease.live(rec, now, alive=lambda pid: False)[0]


def test_no_fix_job_for_a_red_whose_fix_is_merged_and_being_tested():
    red = {"state": "red", "last_green": "a" * 40, "first_red": "b" * 40, "pending": True, "fix_landed": 2301}
    assert mainred.due(red, {}, 0, 24) == ""
    assert mainred.due(dict(red, fix_landed=0), {}, 0, 24)
    assert mainred.due(dict(red, pending=False), {}, 0, 24)            # the run ended red: the fix was not enough
    assert mainred.fix_landed(["Merge pull request #5 from x/feat/y", "Merge pull request #2301 from x/fix/main-map\n\nz"]) == 2301
    assert mainred.fix_landed(["Merge pull request #5 from x/fix/mainly-this", "fix/main-x"]) == 0


def test_the_reader_asks_what_merged_after_the_red_run():
    class GH:
        slug = "o/r"

        def _json(self, *a):
            if a[0] == "run":
                return [{"status": "queued", "conclusion": "", "headSha": "ccc", "event": "push"},
                        {"status": "completed", "conclusion": "failure", "headSha": "bbb", "event": "push"},
                        {"status": "completed", "conclusion": "success", "headSha": "aaa", "event": "push"}]
            if a[1].endswith("compare/bbb...main"):
                return {"commits": [{"sha": "ccc", "commit": {"message": "Merge pull request #9 from o/fix/main-map"}}]}
            return {}
    assert mainred.read(GH())["fix_landed"] == 9


def test_a_second_write_in_the_same_file_time_tick_is_read():
    import json
    path = tasks.ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = lambda title: json.dumps({"id": "T1", "status": "started", "title": title}) + "\n"  # noqa: E731
    path.write_text(line("a"), encoding="utf-8")
    tick = path.stat().st_mtime_ns
    assert tasks.ledger()["T1"]["title"] == "a"
    path.write_text(line("b"), encoding="utf-8")            # the same length and the same time: only the words differ
    os.utime(path, ns=(tick, tick))
    assert tasks.ledger()["T1"]["title"] == "b"
