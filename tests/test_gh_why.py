"""G19.230: `fieldkit gh why` says why an unfinished GitHub job has not ended. Made-up `gh` answers, no network."""
import json
import re
from datetime import datetime, timezone

from pathlib import Path

from fieldkit.github import why

NOW = datetime(2026, 12, 27, 9, 20, tzinfo=timezone.utc).timestamp()
BOUNDS = {"step_s": 5400, "job_s": 7200, "idle_s": 120, "test_s": 1200}
HELD_NOTE = [{"title": "test part 6/8 held", "message": "NO NEW LINE for 1500 s"}]


def iso(minutes_before):
    return datetime.fromtimestamp(NOW - minutes_before * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sibling(n, took):
    return {"id": n, "name": f"shard (windows-latest, {n})", "status": "completed", "conclusion": "success",
            "workflow_name": "tests", "started_at": iso(100), "completed_at": iso(100 - took)}


def running(started_min_ago, step_min_ago=None, n=6, name=None, step="the tests covering the change", workflow="tests"):
    return {"id": n, "node_id": f"CR_{n}", "name": name or f"shard (windows-latest, {n})", "status": "in_progress",
            "workflow_name": workflow, "started_at": iso(started_min_ago),
            "steps": [{"name": step, "status": "in_progress",
                       "started_at": iso(step_min_ago if step_min_ago is not None else started_min_ago)}]}


class FakeGh:
    """`notes` = {job id: its annotations}; `broken` = the words with which every annotation read fails."""
    def __init__(self, jobs, notes=None, runs=None, missing=False, broken=""):
        self.jobs, self.notes, self.runs, self.missing, self.calls = jobs, notes or {}, runs or [], missing, []
        self.broken = broken

    def annotations(self, query):
        if self.broken:
            return None, self.broken
        ids = json.loads(re.search(r"ids:(\[.*?\])", query).group(1))
        return {"data": {"nodes": [{"id": i, "annotations": {"pageInfo": {"hasNextPage": False}, "nodes": self.notes.get(int(i[3:]), [])}}
                                   for i in ids]}}, ""

    def json(self, *args):
        url = args[1]
        self.calls.append(url)
        if url == "graphql":
            return self.annotations(args[3])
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


def test_quick_siblings_early_in_a_run_do_not_hold_a_job():
    r = verdict([sibling(1, 2), sibling(2, 3), running(20)])         # 20 min > 3 x 3, but under the 30 min floor
    assert r["verdict"] == "RUNNING" and r["passed"] == []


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
    assert "step budget 90 min" in r["line"]


TESTS_YML = """name: tests   # the fast path
on: [push]
jobs:
  coverage:
    timeout-minutes: 10
    steps:
      - {name: One master plan, run: x}
  shard-windows-latest:
    name: shard (windows-latest, ${{ matrix.shard }})
    timeout-minutes: 120
    strategy: {matrix: {shard: [1, 2]}}
    steps:
      - {name: set up, run: x}
      - name: the tests covering the change
        env: {FIELDKIT_STEP_BUDGET_S: "5400"}
        run: x
"""
PROOFS_YML = """name: proofs
on: [push]
jobs:
  prove:
    timeout-minutes: 340
    strategy: {matrix: {shard: [1, 2]}}
    steps:
      - {name: the proofs, run: x}
"""


def checkout(folder):
    flows = folder / ".github" / "workflows"
    flows.mkdir(parents=True)
    (folder / ".github" / "ci.yaml").write_text("hang:\n  idle: 120\n  test_minutes: 20\n", encoding="utf-8")
    (flows / "tests.yml").write_text(TESTS_YML, encoding="utf-8")
    (flows / "proofs.yml").write_text(PROOFS_YML, encoding="utf-8")
    return folder


def one(job, root, jobs=(), **fake):
    """-> the verdict of one running job of a run, read through the whole command."""
    return why._verdicts(FakeGh([*jobs, job], **fake), [*jobs, job], root, NOW)[-1]


def test_bounds_read_the_files_of_the_checkout(tmp_path):
    root = checkout(tmp_path)
    assert {**why.bounds(root), **why.own_bounds(running(5), why.own_jobs(root, "tests"))} == BOUNDS
    assert why.bounds(tmp_path / "nowhere") == why.bounds(None) == {"idle_s": None, "test_s": None}
    assert why.own_jobs(root, "no such workflow") == why.own_jobs(None, "tests") == {}


def test_the_step_budget_is_only_for_the_step_that_sets_it(tmp_path):
    root = checkout(tmp_path)
    assert one(running(20, step_min_ago=10), root)["ends_at"] == NOW - 10 * 60 + 5400
    assert one(running(20, step_min_ago=10, step="set up"), root)["ends_at"] == NOW - 20 * 60 + 7200


def test_a_coverage_job_ends_at_its_own_limit_not_at_the_test_budget(tmp_path):
    r = one(running(5, name="coverage", step="One master plan"), checkout(tmp_path))
    assert r["verdict"] == "RUNNING" and r["ends_at"] == NOW - 5 * 60 + 600


def test_a_proofs_job_older_than_the_test_budget_is_not_held(tmp_path):
    r = one(running(120, name="prove (1)", step="the proofs", workflow="proofs"), checkout(tmp_path))
    assert r["verdict"] == "RUNNING" and r["passed"] == [] and r["ends_at"] == NOW - 120 * 60 + 340 * 60


def test_a_job_past_its_own_limit_is_held(tmp_path):
    r = one(running(12, name="coverage", step="One master plan"), checkout(tmp_path))
    assert r["verdict"] == "HELD" and "its own time limit (10 min)" in r["line"]


def test_a_job_the_files_do_not_name_has_no_known_end(tmp_path):
    r = one(running(200, name="e2e / something else"), checkout(tmp_path))
    assert r["verdict"] == "RUNNING" and r["ends_at"] is None and "end time not known" in r["line"]


def test_another_repository_is_never_judged_by_the_files_of_this_folder(monkeypatch):
    monkeypatch.setattr(why.ghact, "default_repo", lambda: "Me/Here")
    assert why._slug("other/one") == ("other/one", None)
    assert why._slug("me/here") == ("me/here", Path("."))
    res = why.why("52077295182", "other/one", gh=FakeGh([running(100)]), now=NOW)
    job = res["runs"][0]["jobs"][0]
    assert job["verdict"] == "RUNNING" and job["ends_at"] is None and res["bounds"]["test_s"] is None


def test_the_real_workflow_files_name_the_limits_of_their_own_jobs():
    root = Path(__file__).resolve().parents[1]
    assert why.own_bounds(running(5), why.own_jobs(root, "tests"))["step_s"]
    assert why.own_bounds(running(5, name="coverage", step="x"), why.own_jobs(root, "tests"))["step_s"] is None
    assert why.own_bounds(running(5, name="prove (1)", step="x"), why.own_jobs(root, "proofs"))["job_s"] > 5400


def test_a_skipped_or_cancelled_sibling_says_nothing_about_the_time():
    for word in ("skipped", "cancelled"):
        r = verdict([dict(sibling(1, 0), conclusion=word), running(2)])
        assert r["verdict"] == "RUNNING" and r["siblings_s"] == []


def test_only_jobs_of_the_same_system_are_siblings():
    ubuntu = dict(sibling(1, 1), name="shard (ubuntu-latest, 1)")
    r = verdict([ubuntu, sibling(2, 14), running(20)])
    assert r["verdict"] == "RUNNING" and r["siblings_s"] == [14 * 60]
    packs = [dict(sibling(1, 1), name="e2e-pack (a)", labels=["ubuntu-latest"]),
             dict(running(20), name="e2e-pack (b)", labels=["windows-latest"])]
    assert verdict(packs)["siblings_s"] == []


def test_every_running_job_has_its_annotations_read_in_one_call(monkeypatch, tmp_path):
    monkeypatch.setattr(why, "_slug", lambda repo: ("o/r", tmp_path))
    gh = FakeGh([running(5, n=n) for n in range(1, 9)], {6: HELD_NOTE})
    res = why.why("52077295182", gh=gh, now=NOW)
    assert [j["job"] for j in res["runs"][0]["jobs"] if j["verdict"] == "HELD"] == ["shard (windows-latest, 6)"]
    assert res["held"] == 1 and res["not_read"] == 0 and gh.calls.count("graphql") == 1 and len(gh.calls) == 2


def test_a_failed_annotation_read_is_said_and_never_exits_0(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(why, "_slug", lambda repo: ("o/r", tmp_path))
    monkeypatch.setattr(why.time, "time", lambda: NOW)
    monkeypatch.setattr(why.ghcore, "reader", lambda: FakeGh([running(5)], broken="HTTP 500: boom"))
    assert why.main(["52077295182"]) == 1
    out = capsys.readouterr().out
    assert "annotations NOT CHECKED: HTTP 500: boom" in out and "nothing is held" not in out
    assert why.main(["52077295182", "--json"]) == 1
    res = json.loads(capsys.readouterr().out)
    assert res["not_read"] == 1 and res["runs"][0]["jobs"][0]["annotations_not_read"] == "HTTP 500: boom"
    monkeypatch.setattr(why.ghcore, "reader", lambda: FakeGh([sibling(1, 2), running(89)], broken="HTTP 500: boom"))
    assert why.main(["52077295182"]) == 3          # time alone still finds it


def test_a_job_missing_from_the_answer_is_not_read():
    class Partial(FakeGh):
        def annotations(self, query):
            d, _ = super().annotations(query)
            d["data"]["nodes"][1] = None
            return dict(d, errors=[{"message": "Could not resolve"}]), ""
    notes = why.read_notes(Partial([]), [running(5, n=1), running(5, n=2)])
    assert notes[1] == [] and isinstance(notes[2], str)


def test_a_run_costs_one_call_for_jobs_and_one_for_annotations(monkeypatch, tmp_path):
    monkeypatch.setattr(why, "_slug", lambda repo: ("o/r", tmp_path))
    gh = FakeGh([sibling(1, 2), sibling(2, 14), running(89)], {6: HELD_NOTE})
    res = why.why("52077295182", gh=gh, now=NOW)
    assert res["held"] == 1 and res["runs"][0]["jobs"][0]["verdict"] == "HELD"
    assert len(gh.calls) == 2 and gh.calls[1] == "graphql"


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


def test_the_wait_says_once_that_it_could_not_read(tmp_path):
    seen, gh = set(), FakeGh([running(5)], broken="HTTP 500: boom")
    first = why.held_in_run(gh, "o/r", 7, seen, root=tmp_path, now=NOW)
    assert len(first) == 1 and first[0].startswith("NOT CHECKED run 7") and "HTTP 500: boom" in first[0]
    assert why.held_in_run(gh, "o/r", 7, seen, root=tmp_path, now=NOW) == []
