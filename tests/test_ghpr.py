"""fieldkit gh pr / gh log: a fake gh stands in for GitHub. The tests fail when a wait is called STUCK, when a time alone
sets a verdict, when a red check is not named, or when an unreadable log crashes the page (owner 2026-12-12)."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fieldkit.github import ghpr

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

def verdicts():
    return {p["number"]: p["verdict"] for p in ghpr.snapshot()["prs"]}

def test_each_state_gets_its_fixed_verdict(fake):
    fake(fake_gh.detail_scenario(time.time()))
    v = verdicts()
    assert v[1] == "MOVING" and v[2] == "WAITING FOR RUNNERS" and v[3] == "RED: own fault"
    assert v[4] == "CONFLICTING" and v[5].startswith("STALE 5 days") and v[7] == "GREEN"

def test_stuck_needs_a_check_past_the_job_limit_not_just_a_long_wait(fake):
    sc = fake_gh.detail_scenario(time.time())
    fake(sc)
    assert verdicts()[6] == "STUCK WITH PROOF"
    sc["pr_detail"][5]["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"][1]["startedAt"] = \
        fake_gh.t(time.time() - 3 * 3600)               # 3 h is slow, not stuck
    fake(sc)
    assert verdicts()[6] == "MOVING"

def test_red_with_main_red_is_not_proven(fake):
    sc = fake_gh.detail_scenario(time.time())
    for n in sc["pr_detail"]:
        n["repository"]["defaultBranchRef"]["target"]["statusCheckRollup"]["state"] = "FAILURE"
    fake(sc)
    assert verdicts()[3] == "RED: not proven"

def test_queued_check_is_never_a_failure(fake):
    fake(fake_gh.detail_scenario(time.time()))
    p = next(x for x in ghpr.snapshot()["prs"] if x["number"] == 2)
    assert p["checks"][1]["state"] == "queued" and "RED" not in p["verdict"]

def test_log_of_a_pr_finds_failing_tests_and_strips_escapes(fake):
    fake(fake_gh.detail_scenario(time.time()))
    r = ghpr.log_for(3, "acme/App")
    j = r["jobs"][0]
    assert j["name"] == "tests-linux" and j["failed_tests"] == ["tests/test_a.py::test_one", "tests/test_b.py::test_two"]
    assert "\x1b" not in json.dumps(r) and j["first_error"]
    assert j["signature"]

REUSE_LINE = ("ci-tests: nothing reused from 2 earlier result file(s) of heads abc1234 - "
              "other runner image or packages: 2\n")


def test_a_named_failing_test_never_gets_a_cause_from_another_line_of_the_log():
    """2026-12-22, PRs 2481 and 2483: the page said ci-shard-timeout and ci-reuse-stays-zero for reds whose log named
    the failing test; the lesson had matched a line every run printed."""
    d = ghpr.digest(REUSE_LINE + "FAILED tests/test_x.py::test_y - AssertionError: the pid file was never written\n")
    assert d["failed_tests"] == ["tests/test_x.py::test_y"]
    assert d["signature"] == "UNRECOGNIZED" and d["also"] == ["ci-reuse-stays-zero"]
    page = ghpr.render_log({"repo": "acme/App", "run": 1, "jobs": [dict(d, name="shard", id=1)], "note": None})
    assert "known cause: UNRECOGNIZED" in page and "also in the log (not what failed): ci-reuse-stays-zero" in page


def test_a_log_with_no_failing_test_keeps_the_cause_found_anywhere_in_it():
    d = ghpr.digest(REUSE_LINE + "the job ended\n")
    assert d["failed_tests"] == [] and d["signature"] == "ci-reuse-stays-zero" and d["also"] == []


SUM_JOB = ('  FIND_SCRIPT: .github/e2e/fieldkit_find.py\ncoverage: success\nE2E: success, L15 E2E: success\n'
           "E2E packs: success\nshards of windows-latest: failure\n##[error]Process completed with exit code 1.\n")


def test_a_job_that_only_sums_up_names_the_part_that_failed():
    """2026-12-22, main run 51180711110: one test failed in a Windows shard; the job that only sums up the shards was
    labelled ci-e2e-find, after the name of an end-to-end script in its own settings, while its log said E2E: success."""
    d = ghpr.digest(SUM_JOB)
    assert d["signature"] == "sum-of-jobs" and "shards of windows-latest ended as failure" in d["cause"]
    assert d["also"] == ["ci-e2e-find"]
    page = ghpr.render_log({"repo": "acme/App", "run": 1, "jobs": [dict(d, name="test", id=1)], "note": None})
    assert "known cause: sum-of-jobs - This job ran no test" in page and "triage-learn" not in page
    passed = ghpr.digest(SUM_JOB.replace("windows-latest: failure", "windows-latest: success"))
    assert passed["signature"] == "ci-e2e-find"            # no part failed: the lesson of the log stays
    two = ghpr.digest("E2E: failure, L15 E2E: cancelled\n")
    assert "E2E ended as failure, L15 E2E ended as cancelled" in two["cause"]
    assert ghpr.digest('echo "coverage: failure"\n')["signature"] == "UNRECOGNIZED"   # the script's text is no result
    named = ghpr.digest(SUM_JOB + "FAILED tests/test_x.py::test_y - AssertionError\n")
    assert named["signature"] == "UNRECOGNIZED"            # a named failing test is the failure, not the sum
    echo = ghpr.digest(SUM_JOB.replace("FIND_SCRIPT: .github/e2e/fieldkit_find.py",
                                       'MAIN_SELECTED: [".github/e2e/fieldkit_find.py"]'))
    assert echo["signature"] == "sum-of-jobs" and echo["also"] == []   # the echoed list of chosen jobs: what ran


def test_the_lesson_of_the_failing_line_comes_before_one_found_elsewhere():
    d = ghpr.digest(REUSE_LINE + "ERROR tests/test_x.py::test_y - Failed: LEAK: tests/test_x.py::test_y left a child "
                    "process running: pid 7 python -m thing\n")
    assert d["signature"] == "ci-killed-by-another-tests-leftover" and d["also"] == ["ci-reuse-stays-zero"]


def test_unreadable_log_is_one_plain_line(fake):
    fake(fake_gh.detail_scenario(time.time()))
    r = ghpr.log_for(900000001, "acme/App")
    unreadable = [j for j in r["jobs"] if j.get("unreadable")]
    assert unreadable and "not there" in unreadable[0]["unreadable"]
    assert "Traceback" not in ghpr.render_log(r)

def test_not_logged_in_is_a_plain_stop(fake, capsys):
    fake({"auth": False})
    assert ghpr.main("pr", ["--fresh"]) == 1
    assert "gh auth login" in capsys.readouterr().out

def test_rate_limited_stops_with_a_line(fake, capsys):
    fake({**fake_gh.detail_scenario(time.time()), "rate": {"remaining": 5, "limit": 5000}})
    assert ghpr.main("pr", ["--fresh"]) == 1
    assert "reads are left" in capsys.readouterr().out

def test_entry_point_json_and_next(fake):
    fake(fake_gh.detail_scenario(time.time()))
    r = subprocess.run([sys.executable, "-m", "fieldkit", "gh", "pr", "--json", "--fresh"], capture_output=True, text=True,
                       cwd=ROOT)
    assert r.returncode == 0 and len(json.loads(r.stdout)["prs"]) == 7
    r = subprocess.run([sys.executable, "-m", "fieldkit", "gh", "pr", "3", "--fresh"], capture_output=True, text=True, cwd=ROOT)
    assert "RED: own fault" in r.stdout and "NEXT: fk gh log 3 --repo acme/App" in r.stdout   # runs as printed

def test_a_red_rollup_past_the_checks_read_is_never_green(fake):
    # GitHub gives at most 100 checks per head; a run with more hides its red shards past them (PR 1168, 2026-12-12)
    sc = fake_gh.detail_scenario(time.time())
    sc["pr_detail"][6]["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["state"] = "FAILURE"
    fake(sc)
    assert verdicts()[7].startswith("RED")

def test_the_log_of_a_hidden_red_finds_the_failed_run_of_the_head():
    class G:
        def json(self, *a):
            return {"workflow_runs": [{"id": 5, "conclusion": "success", "html_url": "x/actions/runs/5"},
                                      {"id": 9, "conclusion": "failure", "html_url": "x/actions/runs/9"}]}, ""
    assert ghpr.failed_run_of_head(G(), "acme/App", "abc") == [{"url": "x/actions/runs/9"}]

def test_the_first_error_is_the_tests_own_line_and_the_tail_stops_before_cleanup():
    log = ("warning: Failed to hardlink files; falling back\nE       AssertionError: two\n"
           "FAILED tests/test_x.py::test_two - AssertionError\n===== 1 failed =====\n"
           "##[group]Post job cleanup.\nCleaning up orphan processes\n")
    d = ghpr.digest(log)
    assert d["first_error"] == "E       AssertionError: two"
    assert d["tail"][-1] == "===== 1 failed =====" and d["failed_tests"] == ["tests/test_x.py::test_two"]
    d = ghpr.digest("warning: cache restore failed, continuing\nE       AssertionError: two\n")   # not noise, still not the cause
    assert d["first_error"] == "E       AssertionError: two"


def test_failed_jobs_reads_the_all_attempts_list_once_for_both_bad_sets():
    asked = []

    class Gh:
        def json(self, *a):
            asked.append(a[1])
            return {"jobs": [{"name": "x", "conclusion": "cancelled"}]}, ""
    got = ghpr.failed_jobs(Gh(), "o/r", 1)
    assert [j["name"] for j in got] == ["x"]
    assert len([u for u in asked if "filter=all" in u]) == 1            # G19.95 B018-11: no second read of the same list
