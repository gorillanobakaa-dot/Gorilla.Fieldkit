"""G19.230: `fieldkit gh why` says why an unfinished GitHub job has not ended. Made-up `gh` answers, no network."""
import json
from datetime import datetime, timezone

from fieldkit.github import why

NOW = datetime(2026, 12, 27, 9, 20, tzinfo=timezone.utc).timestamp()
BOUNDS = {"step_s": 5400, "idle_s": 120, "test_s": 1200}


def iso(minutes_before):
    return datetime.fromtimestamp(NOW - minutes_before * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sibling(n, took):
    return {"id": n, "name": f"shard (windows-latest, {n})", "status": "completed", "conclusion": "success",
            "started_at": iso(100), "completed_at": iso(100 - took)}


def running(started_min_ago, step_min_ago=None):
    return {"id": 6, "name": "shard (windows-latest, 6)", "status": "in_progress", "started_at": iso(started_min_ago),
            "steps": [{"name": "the tests covering the change", "status": "in_progress",
                       "started_at": iso(step_min_ago if step_min_ago is not None else started_min_ago)}]}


class FakeGh:
    def __init__(self, jobs, notes=None, runs=None, missing=False):
        self.jobs, self.notes, self.runs, self.missing, self.calls = jobs, notes or [], runs or [], missing, []

    def json(self, *args):
        url = args[1]
        self.calls.append(url)
        if "/annotations" in url:
            return self.notes, ""
        if "/jobs" in url:
            return (None, "HTTP 404: Not Found") if self.missing else ({"jobs": self.jobs}, "")
        if "head_sha" in url:
            return {"workflow_runs": self.runs}, ""
        if "/pulls/" in url:
            return {"state": "open", "head": {"sha": "abc", "ref": "b"}, "base": {"ref": "main"}}, ""
        return None, "HTTP 500: unexpected " + url


def verdict(jobs, notes=None):
    return why.judge(jobs[-1], jobs, notes or [], BOUNDS, NOW, busy=1)


def test_waiting_when_queued():
    r = verdict([{"id": 6, "name": "shard (windows-latest, 6)", "status": "queued"}])
    assert r["verdict"] == "WAITING" and "queued" in r["line"]


def test_running_inside_three_times_the_slowest_sibling():
    r = verdict([sibling(1, 2), sibling(2, 14), running(30)])        # 30 min < 3 x 14
    assert r["verdict"] == "RUNNING" and r["passed"] == []


def test_held_older_than_three_times_the_slowest_sibling():
    r = verdict([sibling(1, 2), sibling(2, 14), running(89)])        # 89 min > 42
    assert r["verdict"] == "HELD" and "slowest finished sibling (42 min)" in r["line"]
    assert "2 min to 14 min" in r["line"] and "the tests covering the change" in r["line"]


def test_gone_when_the_run_no_longer_exists(monkeypatch, tmp_path):
    monkeypatch.setattr(why, "_slug", lambda repo: ("o/r", tmp_path))
    assert why.read_jobs(FakeGh([], missing=True), "o/r", 52077295182) is None
    res = why.why("52077295182", gh=FakeGh([], missing=True), now=NOW)
    assert res["held"] == 0 and res["runs"][0]["jobs"][0]["verdict"] == "GONE"


def test_held_words_of_the_annotation_reach_the_line():
    note = [{"title": "test part 6/8 held", "message": "NO NEW LINE for 1500 s; worker gw2 crashed"}]
    r = verdict([sibling(1, 2), sibling(2, 14), running(20)], note)  # young, yet the job says it is held
    assert r["verdict"] == "HELD" and r["passed"] == []
    assert "test part 6/8 held: NO NEW LINE for 1500 s; worker gw2 crashed" in r["line"]


def test_end_time_comes_from_the_step_budget():
    r = verdict([sibling(1, 2), running(89, step_min_ago=89)])
    assert r["verdict"] == "HELD" and r["ends_at"] == NOW - 89 * 60 + 5400
    assert "step budget (90 min)" in r["line"]


def test_bounds_read_the_files_of_the_checkout(tmp_path):
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "ci.yaml").write_text("hang:\n  idle: 120\n  test_minutes: 20\n", encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "tests.yml").write_text('env:\n  FIELDKIT_STEP_BUDGET_S: "5400"\n', encoding="utf-8")
    assert why.bounds(tmp_path) == BOUNDS
    assert why.bounds(tmp_path / "nowhere") == {"step_s": None, "idle_s": None, "test_s": None}


def test_a_run_costs_one_call_for_jobs_and_one_for_annotations(monkeypatch, tmp_path):
    monkeypatch.setattr(why, "_slug", lambda repo: ("o/r", tmp_path))
    gh = FakeGh([sibling(1, 2), sibling(2, 14), running(89)], [{"title": "test part 6/8 held", "message": "x"}])
    res = why.why("52077295182", gh=gh, now=NOW)
    assert res["held"] == 1 and res["runs"][0]["jobs"][0]["verdict"] == "HELD"
    assert len(gh.calls) == 2 and "/annotations" in gh.calls[1]


def test_a_pull_request_number_finds_its_unfinished_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(why, "_slug", lambda repo: ("o/r", tmp_path))
    gh = FakeGh([sibling(1, 2), running(10)], runs=[{"id": 7, "status": "in_progress"}, {"id": 8, "status": "completed"}])
    assert [r["run"] for r in why.why("3522", gh=gh, now=NOW)["runs"]] == [7]


def test_unreadable_github_is_not_checked_never_clean(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(why, "_slug", lambda repo: ("o/r", tmp_path))

    class Down(FakeGh):
        def json(self, *a):
            return None, "HTTP 500: boom"
    monkeypatch.setattr(why.ghcore, "reader", lambda: Down([]))
    assert why.main(["52077295182"]) == 1
    assert "NOT CHECKED" in capsys.readouterr().out


def test_main_exit_codes_and_next_line(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(why, "_slug", lambda repo: ("o/r", tmp_path))
    monkeypatch.setattr(why.time, "time", lambda: NOW)
    monkeypatch.setattr(why.ghcore, "reader", lambda: FakeGh([sibling(1, 2), sibling(2, 14), running(89)]))
    assert why.main(["52077295182", "--json"]) == 3
    assert json.loads(capsys.readouterr().out)["held"] == 1
    assert why.main(["52077295182"]) == 3
    out = capsys.readouterr().out
    assert "HELD shard (windows-latest, 6)" in out and "NEXT:" in out
    monkeypatch.setattr(why.ghcore, "reader", lambda: FakeGh([sibling(1, 2), running(5)]))
    assert why.main(["52077295182"]) == 0
    assert why.main(["abc"]) == 2


def test_the_wait_says_a_held_job_once(tmp_path):
    gh = FakeGh([sibling(1, 2), sibling(2, 14), running(89)], runs=[{"id": 7, "status": "in_progress"}])
    seen = set()
    first = why.held_lines(gh, "o/r", "abc", seen, root=tmp_path, now=NOW)
    assert len(first) == 1 and first[0].startswith("HELD shard")
    assert why.held_lines(gh, "o/r", "abc", seen, root=tmp_path, now=NOW) == []
