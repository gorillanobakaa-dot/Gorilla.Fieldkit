"""fk gh speed: the tests fail when a red run is blamed on the wrong cause, a re-run's hidden red is lost, jobs at once
are counted wrong, or a runner limit is claimed without proof."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.github import ghspeed

ROOT = Path(__file__).resolve().parents[1]
NOW = 1_800_000_000.0


def run(i, ev, concl, at, sha=None, branch="fix/x", wf="ci", attempt=1):
    return {"id": i, "event": ev, "status": "completed", "conclusion": concl, "attempt": attempt, "workflow": wf,
            "branch": "main" if ev == "push" else branch, "sha": sha or f"s{i}", "created": at, "started": at,
            "updated": at + 600}


def job(name, concl="success", start=0, end=60):
    return {"name": name, "conclusion": concl, "status": "completed", "os": "linux", "started": start,
            "completed": end}


def test_causes_timeout_flaky_main_red_own_and_unknown():
    runs = [run(1, "push", "failure", 1000),                                  # main red from 1600 on
            run(2, "pull_request", "failure", 2000),                          # same failed job as main
            run(3, "pull_request", "failure", 2000),                          # its own failed job
            run(4, "pull_request", "failure", 2000, sha="same"), run(5, "pull_request", "success", 3000, sha="same"),
            run(6, "pull_request", "timed_out", 2000),
            run(7, "pull_request", "success", 2000, attempt=2),               # hidden red of a re-run
            run(8, "pull_request", "failure", 2000)]                          # jobs never read
    jobs = {1: [job("test linux", "failure")], 2: [job("test linux", "failure")], 3: [job("lint", "failure")]}
    spells = ghspeed.red_main(runs, "main")
    passed = {(r["sha"], r["workflow"]) for r in runs if r["conclusion"] == "success"}
    got = [ghspeed.cause(r, jobs, spells, passed) for r in runs if r["id"] in (1, 2, 3, 4, 6, 7, 8)]
    assert got == ["own", "main_red", "own", "flaky", "timeout", "flaky", "unknown"]
    assert ghspeed.is_red(runs[6]) and not ghspeed.is_red(runs[4])


def test_a_green_main_run_ends_the_red_spell():
    runs = [run(1, "push", "failure", 1000), run(2, "push", "success", 2000), run(3, "pull_request", "failure", 4000)]
    spells = ghspeed.red_main(runs, "main")
    assert [(a, b) for a, b, _wf, _id in spells] == [(1600, 2600)]
    assert ghspeed.cause(runs[2], {}, spells, set()) == "own"


def test_slots_count_jobs_at_once_and_time_over_the_free_limit():
    s = ghspeed.slots([(0, 600), (0, 600), (0, 300), (600, 900)], 0, 1200, 2)
    assert s["peak"] == 3 and s["over_free_min"] == 5 and s["at_free_min"] == 10 and s["job_minutes"] == 30


def test_a_job_ending_as_another_starts_is_not_two_at_once():
    assert ghspeed.slots([(0, 60), (60, 120)], 0, 200, 20)["peak"] == 1


def test_a_job_cancelled_while_waiting_never_took_a_slot():
    ghost = dict(job("t", "cancelled", 100, 900), created=100)
    ran = dict(job("t", "cancelled", 100, 900), created=40)
    assert ghspeed.intervals({1: [ghost]}) == [] and ghspeed.intervals({1: [ran]}) == [(100, 900)]


def test_the_limit_is_claimed_only_above_the_free_one():
    res = {"account_slots": {"peak": 20, "at_free_min": 9, "over_free_min": 0, "at_pro_min": 0},
           "limit": {"free": 20, "pro": 40, "plan_from_api": ghspeed.NM}}
    assert "never above the Free limit" in ghspeed.limit_line(res)
    res["account_slots"].update(peak=37, over_free_min=22)
    assert "at least 37" in ghspeed.limit_line(res)


def test_one_query_window_per_day_covers_the_whole_span():
    days = ghspeed.windows(NOW - 14 * 86400, NOW)
    assert days[0][1] == NOW - 14 * 86400 and days[-1][2] == NOW and len(days) == 15
    assert all(b - a < 86400 for _l, a, b in days)


def test_report_and_cli_with_a_fake_github(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parent))
    import fake_gh
    import time
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FIELDKIT_GH", json.dumps([sys.executable, str(Path(fake_gh.__file__))]))
    monkeypatch.setenv("FIELDKIT_LOWPRIO", "0")
    sc = tmp_path / "sc.json"
    sc.write_text(json.dumps(fake_gh.history_scenario(time.time())), encoding="utf-8")
    monkeypatch.setenv("FAKE_GH_SCENARIO", str(sc))
    res = ghspeed.speed(since_s=86400)
    r = res["repos"][0]
    assert r["repo"] == "acme/App" and r["events"]["pull_request"]["causes"]["flaky"] == 1
    assert res["coverage"]["runs_with_jobs_read"] == res["coverage"]["runs_finished"] == 5
    assert ghspeed.render(res).startswith("merges today 0 / goal 2000")
    p = subprocess.run([sys.executable, "-m", "fieldkit", "gh", "speed", "--since", "soon"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert p.returncode == 2 and "NEXT: fk gh speed" in p.stdout


def test_a_job_budget_of_zero_reads_nothing_new(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path / "cache"))
    jobs, finished = ghspeed.read_jobs(None, [dict(run(1, "push", "failure", 0), repo="a/b")], 0)
    assert jobs == {} and finished == 1


def test_a_finished_day_is_listed_once_and_today_is_always_listed(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path))
    asked = []

    def fake_list(gh, repo, a, pages=10, until=None):
        asked.append(a)
        return [{"id": a, "status": "completed"}]
    monkeypatch.setattr(ghspeed.ghhist, "list_runs", fake_list)
    now = 10 * ghspeed.DAY + 500
    days = ghspeed.windows(now - 2 * ghspeed.DAY, now)
    first, _ = ghspeed.read_runs(None, "o/r", days, now=now)
    again, _ = ghspeed.read_runs(None, "o/r", days, now=now)
    assert len(first) == len(again) == 3
    assert len(asked) == 3 + 1                     # G19.96: the two finished days stay on disk; today is asked again


class _Merges:
    """GitHub's search over `times`: at most 1000 are listed, as on GitHub; counts the questions."""
    def __init__(self, times):
        self.times, self.asked = times, 0

    def json(self, *args):
        self.asked += 1
        a, b = next(x for x in args if x.startswith("q=")).split("merged:")[1].split("..")
        hit = [t for t in self.times if ghspeed.ts(a) <= t <= ghspeed.ts(b)]
        at = int(next((x[6:] for x in args if x.startswith("after=")), 0))
        nodes = [{"number": t, "createdAt": ghspeed.iso(t), "mergedAt": ghspeed.iso(t)} for t in hit[at:at + 100]]
        more = at + 100 < min(len(hit), 1000)
        return {"data": {"search": {"issueCount": len(hit), "nodes": nodes,
                                    "pageInfo": {"hasNextPage": more, "endCursor": str(at + 100)}}}}, ""


def test_a_quiet_repository_is_asked_once_and_a_busy_one_is_read_whole():
    start = 1_700_000_000
    quiet = _Merges([])
    assert ghspeed.read_merged(quiet, "o/r", start, start + 14 * ghspeed.DAY) == ([], 0) and quiet.asked == 1
    busy = _Merges([start + 400 * i for i in range(2500)])
    got, cut = ghspeed.read_merged(busy, "o/r", start, start + 14 * ghspeed.DAY)
    assert cut == 0 and sorted(m["number"] for m in got) == busy.times


def test_a_search_that_fails_is_said():
    class Gone:
        def json(self, *_a):
            return None, "no network"
    assert ghspeed.read_merged(Gone(), "o/r", 0, ghspeed.DAY) == ([], 1)


def test_no_new_run_is_begun_after_the_time_is_used(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path))
    asked = []
    monkeypatch.setattr(ghspeed.ghhist, "jobs_of", lambda _gh, r: asked.append(r["id"]) or [])
    runs = [dict(run(i, "push", "success", i), repo="a/b") for i in range(1, 5)]
    (tmp_path / "jobs").mkdir()
    (tmp_path / "jobs" / f"1-{runs[0]['attempt']}.json").write_text("[]", encoding="utf-8")
    assert ghspeed.read_jobs(None, runs, 10, seconds=-1) == ({1: []}, 4) and asked == [1]
    assert set(ghspeed.read_jobs(None, runs, 10)[0]) == {1, 2, 3, 4}


def test_a_finished_day_with_more_runs_than_github_lists_is_stored_too(tmp_path):
    f = tmp_path / "day.json"
    ghspeed._keep_finished_day(f, [{"status": "completed"}] * 1000, 100, 1000)
    assert len(ghspeed._finished_day(f)) == 1000
