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
    kw.setdefault("limits", {"linux": 21, "windows": 20, "macos": 5})   # the fake scenario's limits, not the account's
    return ghnow.snapshot(**kw)


def test_busy_counts_running_and_queued_per_system(fake):
    fake(fake_gh.busy_scenario(time.time()))
    r = snap()
    w, lin, m = r["runners"]["windows"], r["runners"]["linux"], r["runners"]["macos"]
    assert (w["busy"], w["free"], w["waiting"]) == (20, 0, 30)          # queued jobs MUST be counted
    assert (lin["busy"], lin["free"], lin["limit"]) == (18, 3, 21)
    assert (m["busy"], m["free"], m["limit"]) == (1, 4, 5)
    assert 33 <= w["oldest_wait_min"] <= 35
    assert w["eta_min"] and w["eta_min"] > 0                              # estimate from the finished 600 s job
    assert r["verdict"].startswith("BUSY: every Windows runner is in use, 30 jobs wait; nothing is broken")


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


def test_a_wait_is_never_called_a_failure(fake):
    now = time.time()
    sc = fake_gh.busy_scenario(now)
    sc["jobs"]["3"] = [fake_gh.job("windows-latest", "queued", now, created_ago=60) for _ in range(3)]
    fake(sc)
    v = snap()["verdict"]
    assert "nothing is broken" in v and "fail" not in v.lower()


def test_not_logged_in_is_one_plain_line(fake):
    fake({"auth": False})
    with pytest.raises(ghnow.Stop) as e:
        snap()
    assert "gh auth login" in e.value.text and e.value.code == 1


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
    assert page.splitlines()[2].startswith("BUSY") and "20/20 busy, 0 free" in page and "18/21 busy, 3 free" in page
    assert "Slow is not stuck" in page and page.rstrip().splitlines()[-1].startswith("NEXT: fk gh --repo acme/Alpha")


def test_the_cache_line_shows_the_busiest_repositories_not_the_first_by_name():
    per = {"acme/aaa": {"running": 0, "waiting": 0}, "acme/bbb": {"running": 0, "waiting": 0},
           "acme/ccc": {"running": 0, "waiting": 0}, "acme/tool": {"running": 30, "waiting": 76},
           "acme/web": {"running": 1, "waiting": 0}}
    assert ghnow.cache_repos(per) == ["acme/tool", "acme/web", "acme/aaa"]
    assert ghnow.cache_repos({}) == []
