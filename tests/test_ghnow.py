"""fieldkit gh / fk ci now: the GitHub sitrep. A fake gh stands in for GitHub; the tests fail when queued jobs are not
counted, when a wait is called a failure, or when a limit is hard-coded (owner 2026-12-12)."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fieldkit.github import ghnow, limits

sys.path.insert(0, str(Path(__file__).parent))
import fake_gh  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FIELDKIT_GH", json.dumps([sys.executable, str(Path(fake_gh.__file__))]))
    monkeypatch.setenv("FIELDKIT_LOWPRIO", "0")
    sc = tmp_path / "sc.json"
    monkeypatch.setenv("FAKE_GH_SCENARIO", str(sc))

    def put(d):
        sc.write_text(json.dumps(d), encoding="utf-8")
    return put


def snap(**kw):
    kw.setdefault("limits", {"linux": 21, "windows": 20, "macos": 5, "total": 40})   # the fake scenario's limits, not the account's
    return ghnow.snapshot(**kw)


def test_busy_counts_running_and_queued_per_system(fake):
    fake(fake_gh.busy_scenario(time.time()))
    r = snap()
    w, lin, m = r["runners"]["windows"], r["runners"]["linux"], r["runners"]["macos"]
    assert (w["busy"], w["free"], w["waiting"]) == (20, 0, 30)          # queued jobs MUST be counted
    assert (lin["busy"], lin["limit"]) == (18, 21)
    assert (m["busy"], m["limit"]) == (1, 5)
    # 39 busy of the account's 40: no system can be freer than the account (one total, 2026-12-13)
    assert r["account"]["total"] == 40 and r["account"]["free"] == 1
    assert lin["free"] == 1 and m["free"] == 1
    assert 33 <= w["oldest_wait_min"] <= 35
    assert w["eta_min"] and w["eta_min"] > 0                              # estimate from the finished 600 s job
    assert r["verdict"].startswith("FULL: the account's 40 GitHub computers are in use")
    assert "30 jobs wait their turn; nothing is broken, but merges are slow until this queue is empty" in r["verdict"]


def test_pull_requests_are_sorted_into_states(fake):
    fake(fake_gh.busy_scenario(time.time()))
    p = snap()["prs"]
    assert (p["open"], p["running"], p["waiting"], p["green"], p["red"], p["conflicting"]) == (5, 1, 1, 1, 1, 1)


def test_last_hour_shows_merged_failed_and_cancelled(fake):
    fake(fake_gh.busy_scenario(time.time()))
    rc = snap()["recent"]
    assert (rc["merged"], rc["failed"], rc["cancelled"]) == (3, 1, 1)


def test_limits_come_from_yaml_and_the_flag(fake):
    fake(fake_gh.busy_scenario(time.time()))
    assert snap(limits={"linux": 18, "windows": 40, "macos": 5})["runners"]["windows"]["free"] == 20
    assert ghnow.config()["limits"] == {k: limits.absolute()[k] for k in limits.OSES}
    assert ghnow.parse_limits("windows=25,bogus=1,linux=x", ghnow.config()["limits"])["windows"] == 25


def test_idle_and_red_main_verdicts(fake):
    fake({"user": "acme", "repos": [], "prs": []})
    assert snap()["verdict"].startswith("IDLE")
    sc = fake_gh.busy_scenario(time.time())
    sc["runs"]["acme/Alpha"]["recent"][2]["conclusion"] = "failure"
    fake(sc)
    assert snap()["verdict"].startswith("RED: main of Alpha")
    newer = dict(sc["runs"]["acme/Alpha"]["recent"][2], id=13, conclusion="cancelled", created_at=fake_gh.t(time.time() - 60))
    sc["runs"]["acme/Alpha"]["recent"].append(newer)      # a newer push replaced its run: main is still red (2026-12-22)
    fake(sc)
    assert snap()["verdict"].startswith("RED: main of Alpha")


def test_a_wait_is_never_called_a_failure(fake):
    now = time.time()
    sc = fake_gh.busy_scenario(now)
    sc["jobs"]["3"] = [fake_gh.job("windows-latest", "queued", now, created_ago=60) for _ in range(3)]
    fake(sc)
    v = snap()["verdict"]
    assert "nothing is broken" in v and "fail" not in v.lower()


def test_every_runner_of_a_system_in_use_with_a_queue_says_busy_and_which_system():
    one = {"busy": 5, "waiting": 2, "limit": 5, "free": 0}
    res = {"runners": {"macos": one}, "recent": {"red_main": []}, "prs": {"open": 1}}
    assert ghnow.verdict(res) == "BUSY: every " + ghnow.OS_NAMES["macos"] + " runner is in use, 2 jobs wait; nothing is broken"
    assert ghnow.verdict({**res, "runners": {"macos": {**one, "free": 1}}}).startswith("WAITING: 5 running")


def test_not_logged_in_is_one_plain_line(fake):
    fake({"auth": False})
    with pytest.raises(ghnow.Stop) as e:
        snap()
    assert e.value.text == "GitHub is not logged in. Run: gh auth login" and e.value.code == 1


def test_low_rate_limit_stops_with_one_line(fake):
    fake({**fake_gh.busy_scenario(time.time()), "rate": {"remaining": 20, "limit": 5000}})
    with pytest.raises(ghnow.Stop) as e:
        snap()
    assert "20 reads are left" in e.value.text


def test_cache_serves_the_second_call_without_gh(fake):
    fake(fake_gh.busy_scenario(time.time()))
    ghnow.save(snap(), "@me", None)
    fake({"auth": False})                                                   # gh would now fail: the cache answers
    assert ghnow.cached("@me", None)["runners"]["windows"]["waiting"] == 30
    assert ghnow.cached("@me", None, now=time.time() + 31) is None


def test_json_command_reports_api_use(fake):
    fake(fake_gh.busy_scenario(time.time()))
    r = subprocess.run([sys.executable, "-m", "fieldkit", "ci", "now", "--json", "--fresh"], capture_output=True,
                       text=True, cwd=ROOT)
    d = json.loads(r.stdout)
    assert r.returncode == 0 and d["api"]["calls"] > 5 and d["api"]["core_remaining"] == 4000


def test_not_logged_in_command_exits_1_without_a_traceback(fake):
    fake({"auth": False})
    r = subprocess.run([sys.executable, "-m", "fieldkit", "gh", "--fresh"], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 1 and "gh auth login" in r.stdout and "Traceback" not in r.stderr


def test_page_reads_top_down_and_names_next(fake):
    fake(fake_gh.busy_scenario(time.time()))
    page = ghnow.render(snap())
    # 39 of the account's 40 computers busy with jobs waiting: the account is FULL, and Linux has only 1 of the
    # account's computers left even though its own row would allow 3
    assert page.splitlines()[2].startswith("FULL") and "20/20 busy, 0 free" in page and "18/21 busy, 1 free" in page
    assert "Slow is not stuck" in page and page.rstrip().splitlines()[-1].startswith("NEXT: fk gh --repo acme/Alpha")


def test_the_cache_line_shows_the_busiest_repositories_not_the_first_by_name():
    per = {"acme/aaa": {"running": 0, "waiting": 0}, "acme/bbb": {"running": 0, "waiting": 0},
           "acme/ccc": {"running": 0, "waiting": 0}, "acme/tool": {"running": 30, "waiting": 76},
           "acme/web": {"running": 1, "waiting": 0}}
    assert ghnow.cache_repos(per) == ["acme/tool", "acme/web", "acme/aaa"]
    assert ghnow.cache_repos({}) == []


def _account_scenario(now, running_lin, running_win, finished_short, queued, queued_ago_min):
    sc = fake_gh.busy_scenario(now)
    sc["runs"]["acme/Alpha"]["in_progress"] = [{"id": 1, "name": "tests", "head_branch": "main"}]
    sc["runs"]["acme/Alpha"]["queued"] = [{"id": 3, "name": "tests", "head_branch": "fix/c"}]
    sc["jobs"] = {"1": [fake_gh.job("ubuntu-latest", "in_progress", now) for _ in range(running_lin)]
                  + [fake_gh.job("windows-latest", "in_progress", now) for _ in range(running_win)]
                  + [fake_gh.job("windows-latest", "completed", now, dur=100) for _ in range(finished_short)],
                  "3": [fake_gh.job("ubuntu-latest", "queued", now, created_ago=queued_ago_min * 60)
                        for _ in range(queued)]}
    return sc


def test_a_full_account_is_named_full_not_free(fake):
    """2026-12-13 05:27: fk gh said 6 Linux + 10 Windows busy, '15 free', 'nothing is broken', 217 waiting. The job
    times showed 40 at once: the account was full. A count at one instant plus per-system limits hid it."""
    now = time.time()
    fake(_account_scenario(now, 6, 10, 24, 30, 30))
    r = snap()
    assert r["account"]["busy"] == 16 and r["account"]["peak_15m"] == 40
    assert r["verdict"].startswith("FULL: the account's 40 GitHub computers are in use (up to 40 at once")
    for o in ("linux", "windows", "macos"):
        assert r["runners"][o]["free"] <= r["account"]["free"]
    assert "Account" in ghnow.render(r) and "up to 40 at once" in ghnow.render(r)


def test_jobs_held_while_the_account_is_idle_are_a_stall(fake):
    now = time.time()
    fake(_account_scenario(now, 1, 0, 0, 30, 30))
    v = snap()["verdict"]
    assert v.startswith("STALL: 30 jobs wait up to 30 min while at most 1 of 40 computers ran")


def test_a_short_wait_with_an_idle_account_is_not_a_stall(fake):
    now = time.time()
    fake(_account_scenario(now, 1, 0, 0, 30, 2))
    assert not snap()["verdict"].startswith("STALL")


def test_peak_counts_jobs_that_overlapped_not_one_instant():
    now = 10_000.0
    jobs = [{"status": "completed", "started": now - 300, "completed": now - 200} for _ in range(5)]
    jobs += [{"status": "completed", "started": now - 250, "completed": now - 100} for _ in range(3)]
    jobs += [{"status": "in_progress", "started": now - 50, "completed": None}]
    jobs += [{"status": "queued", "started": None, "completed": None} for _ in range(9)]
    jobs += [{"status": "completed", "started": now - 5000, "completed": now - 4000}]      # outside the 15 min
    assert ghnow.peak_at_once(jobs, now) == 8


def test_nine_tenths_of_the_account_with_a_queue_is_full(fake):
    """05:52: 30 busy, 36 at once in 15 min, 102 waiting: the hand-over gap between short jobs keeps it under 40."""
    now = time.time()
    fake(_account_scenario(now, 8, 22, 6, 30, 5))
    r = snap()
    assert r["account"]["peak_15m"] == 36
    assert r["verdict"].startswith("FULL: the account's 40 GitHub computers are in use (up to 36 at once")


def test_in_progress_without_a_runner_is_waiting_not_busy(fake):
    """G14.97: 2026-12-13 fk gh said 16 busy while 1 job really ran; GitHub marks a job in_progress before a
    computer takes it. Only a job a runner holds is busy; the rest wait (so a stall is not hidden)."""
    now = time.time()
    sc = fake_gh.busy_scenario(now)
    sc["jobs"]["1"] = ([fake_gh.job("windows-latest", "in_progress", now)]
                       + [fake_gh.job("windows-latest", "in_progress", now, created_ago=40 * 60, runner=False)
                          for _ in range(9)])
    fake(sc)
    w = snap()["runners"]["windows"]
    assert w["busy"] == 1
    assert w["waiting"] == 30 + 9


def test_g19_325_the_stall_line_names_its_threshold_and_does_not_blame_github_as_fact(fake):
    fake(_account_scenario(time.time(), 1, 0, 0, 30, 30))
    v = snap()["verdict"]
    assert v.startswith("STALL:")
    assert f"{ghnow.STALL_MIN} min or more" in v and "may be holding them back" in v
    assert "GitHub is holding" not in v
