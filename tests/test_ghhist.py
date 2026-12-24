"""fk gh runs, fk gh branches, fk gh --since: the tests fail when a branch is sorted into the wrong kind, a skipped
job pollutes the queue wait, a red main's repair time is lost, finished runs are paid for twice, or an unknown is
guessed instead of named NOT MEASURED."""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fieldkit.github import ghhist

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


def test_since_parses_hours_days_and_refuses_junk():
    assert ghhist.parse_since("48h") == 48 * 3600 and ghhist.parse_since("7d") == 7 * 86400
    assert ghhist.parse_since("90m") == 5400 and ghhist.parse_since("soon") is None


def test_branches_are_sorted_into_kinds_and_main_is_skipped(fake):
    fake(fake_gh.history_scenario(time.time()))
    r = ghhist.branches_view()
    kinds = {b["name"]: b["kind"] for b in r["branches"]}
    assert kinds == {"done": "merged-not-deleted", "dropped": "closed-not-deleted", "old": "stale-no-pr",
                     "fresh": "no-pr", "live": "open-pr"}
    page = ghhist.render_branches(r)
    assert "1 merged but not deleted" in page and "deletes nothing" in page and "ship prune" in page


def test_runs_show_waiting_as_waiting_and_cancel_by_as_not_measured(fake):
    fake(fake_gh.history_scenario(time.time()))
    r = ghhist.runs_view(since_s=86400)
    assert r["counts"]["queued"] == 1 and r["counts"]["failed"] == 2 and r["counts"]["cancelled"] == 1
    assert r["live"][0]["systems"] == ["windows"]
    page = ghhist.render_runs(r)
    assert "WAITING" in page and "NOT MEASURED" in page and "Slow is not stuck" in page
    assert page.rstrip().splitlines()[-1].startswith("NEXT: fk gh log ")


def test_lookback_queue_wait_skips_skipped_jobs_and_measures_red_to_green(fake):
    fake(fake_gh.history_scenario(time.time()))
    r = ghhist.lookback(since_s=48 * 3600)
    q = r["runs"]["queue"]
    assert q["linux"]["wait_median_s"] == pytest.approx(120, abs=2)        # 120, 600, 0 -> median 120
    assert q["windows"]["wait_median_s"] == pytest.approx(60, abs=2)       # the skipped job (0 s) is not counted
    m = r["main"]["acme/App"]
    assert m["red"] is False and m["red_spells"] == 1
    assert m["red_to_green_median_s"] == pytest.approx(3600 + 600, abs=5)  # red at -7200, green run ended at -3000
    assert r["flaky"]["passed_on_rerun"] == 1
    assert r["prs"]["merged"] == 4 and r["prs"]["merged_per_day"] == 2.0
    assert [x["tag"] for x in r["releases"]] == ["v2"]
    assert r["runs"]["cancelled_by"].startswith("NOT MEASURED")
    assert "Main of App: green since" in ghhist.render_lookback(r)
    m.update(red=True, red_in=["proofs"])                                  # which suite is red: the tests may be green
    assert "Main of App: RED in proofs since" in ghhist.render_lookback(r)


def test_finished_runs_are_read_once(fake):
    fake(fake_gh.history_scenario(time.time()))
    first = ghhist.lookback(since_s=48 * 3600)["api"]["calls"]
    second = ghhist.lookback(since_s=48 * 3600)["api"]["calls"]
    assert second <= first - 5                                              # five finished runs' jobs come from disk


def test_since_flag_routes_to_the_lookback_and_refuses_junk(fake):
    fake(fake_gh.history_scenario(time.time()))
    r = subprocess.run([sys.executable, "-m", "fieldkit", "gh", "--since", "48h", "--json", "--fresh"],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and json.loads(r.stdout)["prs"]["merged"] == 4
    r = subprocess.run([sys.executable, "-m", "fieldkit", "gh", "runs", "--since", "soon"], capture_output=True,
                       text=True, cwd=ROOT)
    assert r.returncode == 2 and "NEXT:" in r.stdout


def test_branches_command_json(fake):
    fake(fake_gh.history_scenario(time.time()))
    r = subprocess.run([sys.executable, "-m", "fieldkit", "gh", "branches", "--json", "--fresh"], capture_output=True,
                       text=True, cwd=ROOT)
    assert r.returncode == 0 and json.loads(r.stdout)["counts"]["merged-not-deleted"] == 1
