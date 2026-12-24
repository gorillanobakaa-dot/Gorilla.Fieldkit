"""fieldkit ciaudit: what CI really ran (2026-11-02: 17 of 38 PR runs ran the whole suite unnoticed)."""
import json

from fieldkit.method import ciaudit

LOGS = {
    1: "test\tstep\t2026Z ci-tests: no test covers releases/parity-pin.yaml: the whole suite\n",
    2: "test\tstep\t2026Z ci-tests: 3 test file(s) cover the change\n",
    3: "ci-tests: no test covers a.yaml, releases/parity-pin.yaml: the whole suite\n",
    4: "ci-tests: no code changed - no tests\n",
    5: "",
}


def fake_gh(args):
    if args[:2] == ["run", "list"]:
        runs = [{"databaseId": i, "event": "pull_request", "headBranch": f"b{i}", "conclusion": "success",
                 "startedAt": "2026-11-01T10:00:00Z", "attempt": 2,
                 "createdAt": "2026-11-01T01:00:00Z", "updatedAt": f"2026-11-01T10:{i * 5:02d}:00Z"} for i in LOGS]
        runs.append({"databaseId": 1, "event": "push", "conclusion": "success", "createdAt": "2026-11-01T10:00:00Z",
                     "updatedAt": "2026-11-01T11:00:00Z"})
        return 0, json.dumps(runs), ""
    return 0, LOGS[int(args[2])], ""


def test_each_run_is_classified_with_its_minutes_and_trigger_files():
    rows = ciaudit.audit("o/r", gh=fake_gh)
    assert [r["kind"] for r in rows] == ["whole", "targeted", "whole", "none", "unknown"]   # the push run is skipped
    assert rows[0]["minutes"] == 5.0 and rows[2]["files"] == ["a.yaml", "releases/parity-pin.yaml"]
    assert rows[0]["lifetime_minutes"] == 545.0 and rows[0]["attempt"] == 2
    s = ciaudit.summary(rows)
    assert s["whole_runs"] == 2 and s["whole_minutes"] == 20.0 and s["whole_share"] == 0.5
    assert s["triggers"][0] == ("releases/parity-pin.yaml", 2)


def test_a_finished_runs_log_is_read_once_across_audits(tmp_path):
    """G19.67: the selection line of a finished run never changes, so the second audit downloads no log."""
    views = []

    def counting(args):
        if args[:2] == ["run", "view"]:
            views.append(args[2])
        return fake_gh(args)

    cache = tmp_path / "ciaudit.json"
    first = ciaudit.audit("o/r", gh=counting, cache=cache)
    assert len(views) == 5
    second = ciaudit.audit("o/r", gh=counting, cache=cache)
    assert len(views) == 5 and [r["kind"] for r in second] == [r["kind"] for r in first]
    assert second[2]["files"] == ["a.yaml", "releases/parity-pin.yaml"]


def test_over_the_budget_exits_3_and_names_the_trigger(monkeypatch, capsys):
    monkeypatch.setattr(ciaudit, "_gh", lambda args, run=None: fake_gh(args))
    assert ciaudit.main(["--repo", "o/r"]) == 3
    out = capsys.readouterr().out
    assert "trigger 2x releases/parity-pin.yaml" in out and "whole-suite share 50%" in out
    assert ciaudit.main(["--repo", "o/r", "--max-whole-share", "0.6"]) == 0


def test_attempt_timeline_counts_queue_and_rerun_gap_once(monkeypatch, capsys):
    attempt_one = {"created_at": "2026-11-01T01:00:00Z", "run_started_at": "2026-11-01T01:01:00Z",
                   "updated_at": "2026-11-01T01:49:00Z", "status": "completed", "conclusion": "failure"}
    attempt_two = {"created_at": "2026-11-01T14:49:00Z", "run_started_at": "2026-11-01T14:51:00Z",
                   "updated_at": "2026-11-01T15:03:00Z", "status": "completed", "conclusion": "success"}
    prefix = "repos/o/r/actions/runs/123"
    records = {prefix: {"run_attempt": 2}, prefix + "/attempts/1": attempt_one,
               prefix + "/attempts/2": attempt_two}
    monkeypatch.setattr(ciaudit, "_gh", lambda args: (0, json.dumps(records[args[1]]), ""))
    assert ciaudit.main(["--repo", "o/r", "--run", "123", "--json"]) == 0
    first, second = json.loads(capsys.readouterr().out)["attempts"]
    assert (first["queue_s"], first["active_s"], first["gap_before_s"]) == (60, 2880, None)
    assert (second["queue_s"], second["active_s"], second["gap_before_s"]) == (120, 720, 46800)
    attempt_two["created_at"] = "2026-11-01T14:51:03Z"
    assert ciaudit.timeline("o/r", 123)["attempts"][1]["queue_s"] is None


def test_gate_costs_scales_to_a_thousand_merges_and_counts_first_attempt_catches():
    """G17.27: shards of one check are one row; a red first attempt is a catch; a green gate shows zero catches."""
    from fieldkit.method import ciaudit
    job = lambda name, mins, conclusion, attempt=1: {
        "name": name, "started_at": "2026-12-20T10:00:00Z", "completed_at": f"2026-12-20T10:{mins:02d}:00Z",
        "conclusion": conclusion, "run_attempt": attempt}
    runs = [{"event": "pull_request", "jobs": [job("shard (windows-latest, 1)", 10, "failure"), job("shard (windows-latest, 2)", 10, "success"),
                                               job("sweep", 1, "success")]},
            {"event": "pull_request", "jobs": [job("shard (windows-latest, 1)", 10, "failure", 2), job("sweep", 1, "success")]},
            {"event": "push", "jobs": [job("nightly", 50, "success")]}]
    rows = {r["check"]: r for r in ciaudit.gate_costs(runs, merges_per_day=1000)}
    assert set(rows) == {"shard (windows-latest)", "sweep"}, "a push run is not a merge's cost"
    shard = rows["shard (windows-latest)"]
    assert shard["runs"] == 3 and shard["caught"] == 1, "only the first attempt's red counts as a catch"
    assert shard["per_day_min"] == 15000 and rows["sweep"]["caught"] == 0


def test_gates_reads_github_through_the_shared_reader_not_bare_gh():
    """G17.27: `ciaudit gates` called the bare `gh` program, which is not signed in for a job session; it reads
    through the one cached reader (ghcore) and needs the repository spelled out."""
    import pytest
    from fieldkit.method import ciaudit

    class Fake:
        def __init__(self):
            self.asked = []

        def json(self, *args):
            self.asked.append(args[1])
            if args[1].endswith("/jobs?per_page=100"):
                return {"jobs": [{"name": "tests (ubuntu, 1/4)", "conclusion": "success"}]}, ""
            return {"workflow_runs": [{"id": 7, "event": "pull_request"}, {"id": 8, "event": "push"}]}, ""
    fake = Fake()
    runs = ciaudit.fetch_runs("o/n", "tests.yml", 1, gh=fake)
    assert runs == [{"id": 7, "event": "pull_request", "jobs": [{"name": "tests (ubuntu, 1/4)", "conclusion": "success"}]}]
    assert fake.asked == ["repos/o/n/actions/workflows/tests.yml/runs?per_page=1", "repos/o/n/actions/runs/7/jobs?per_page=100"]
    with pytest.raises(RuntimeError):
        ciaudit.fetch_runs("", "tests.yml", 1, gh=fake)


def test_gates_skip_jobs_that_ran_nothing():
    """G17.27: a skipped job (completed before its start stamp) counted as a run with negative minutes, so every
    skipped e2e job showed -555 min/day and 'CATCHES NOTHING'."""
    from fieldkit.method import ciaudit
    runs = [{"id": 1, "event": "pull_request", "jobs": [
        {"name": "e2e", "conclusion": "skipped", "started_at": "2026-12-23T10:05:00Z", "completed_at": "2026-12-23T10:00:00Z"},
        {"name": "shard (ubuntu-latest)", "conclusion": "success", "run_attempt": 1,
         "started_at": "2026-12-23T10:00:00Z", "completed_at": "2026-12-23T10:03:00Z"}]}]
    rows = ciaudit.gate_costs(runs)
    assert [r["check"] for r in rows] == ["shard (ubuntu-latest)"] and rows[0]["minutes"] == 3.0
