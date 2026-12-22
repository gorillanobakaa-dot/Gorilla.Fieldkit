"""G17.34 part 2: a stage reads the plan and GitHub; the whole plan in one line; an old page says so; false plan rows.
Mutation plan: tests/roadmap_fresh_mutations.yaml."""
import json
import os
import subprocess
import time

import pytest

from fieldkit.roadmap import cli, core

ROWS = {"G1.1": "DONE: shipped", "G1.2": "PARTLY: half", "G1.3": "OPEN: not started", "G1.4": "PARKED: later", "G1.5": "DROPPED: no"}
PLAN_CFG = {"name": "P", "language": "en", "sources": {"git": True, "plan_rows": True}}
CFG = {"name": "Toy", "language": "en", "sources": {"git": True}, "stages": [{"id": "A", "title": "Parse"}]}


def git(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def toy(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("x")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "first thing")
    return tmp_path


def plan(toy, rows):
    d = toy / "docs" / "plan" / "rows"
    d.mkdir(parents=True)
    for k, v in rows.items():
        (d / f"{k}.md").write_text(f"---\nstate: {v}\nplan: x\n---\ntext\n", encoding="utf-8")
    git(toy, "add", ".")
    git(toy, "commit", "-qm", "rows")
    git(toy, "update-ref", "refs/remotes/origin/main", "HEAD")


def test_a_stage_takes_its_state_from_the_plan_row_not_from_a_typed_word(toy):
    plan(toy, ROWS)
    cfg = dict(PLAN_CFG, stages=[{"id": "A", "title": "One", "row": "G1.1", "state": "todo"},
                                 {"id": "B", "title": "Two", "row": "G1.2"}, {"id": "C", "title": "Three", "row": "G1.3"}])
    m = core.model(cfg, toy)
    assert [s["_state"] for s in m["stages"]] == ["done", "doing", "todo"]
    assert m["clash"] == [{"stage": "A", "typed": "todo", "true": "done"}]


def test_a_stage_takes_its_state_from_pull_requests_and_a_list_is_allowed(toy, monkeypatch):
    monkeypatch.setattr(core, "pr_states", lambda repo, nums, facts=None: {1: "MERGED", 2: "MERGED", 3: "OPEN", 4: "CLOSED"})
    cfg = {"name": "P", "language": "en", "sources": {"git": True}, "stages": [
        {"title": "a", "pr": [1, 2]}, {"title": "b", "pr": 3, "state": "done"}, {"title": "c", "pr": 4}, {"title": "d", "pr": [1, 3]}]}
    m = core.model(cfg, toy)
    assert [s["_state"] for s in m["stages"]] == ["done", "doing", "todo", "doing"]
    assert m["clash"][0]["stage"] == "b"


def test_rows_are_read_at_origin_main_not_in_the_folder(toy):
    plan(toy, ROWS)
    (toy / "docs" / "plan" / "rows" / "G1.3.md").write_text("---\nstate: DONE: local only\nplan: x\n---\nt\n", encoding="utf-8")
    rows, where = core.rows_at(toy)
    assert where == "origin/main" and rows["G1.3"].startswith("OPEN")


def test_the_page_says_the_whole_plan_in_one_line_with_no_row_code(toy):
    plan(toy, ROWS)
    text = core.write(dict(PLAN_CFG, stages=[{"id": "S1", "title": "One", "row": "G1.1"}]), toy, toy / "R.md")
    assert "The whole plan: 1 of 4 done, 2 still open, 1 parked, 1 closed today" in text
    assert "G1.2" not in text and "G1.4" not in text


def test_the_page_says_how_often_it_is_refreshed(toy):
    text = core.write(CFG, toy, toy / "R.md")
    assert "Refreshed every 15 min" in text and "older than 30 min" in text


def test_an_old_page_says_it_is_old_and_why(toy):
    out = toy / "R.md"
    core.write(CFG, toy, out)
    now = time.time()
    os.utime(out, (now, now))
    assert core.age_line(out, now + 29 * 60) == ""
    line = core.age_line(out, now + 31 * 60)
    assert line.startswith("OLD PAGE") and "30 min" in line and "fk hog install" in line
    out.write_text("<!-- fk-roadmap stale -->\n", encoding="utf-8")
    os.utime(out, (now, now))
    assert "refresh failed" in core.age_line(out, now + 31 * 60)
    assert core.age_line(toy / "nope.md", now).startswith("OLD PAGE")
    assert "PÁGINA VIEJA" in core.age_line(out, now + 31 * 60, lang="es")


def test_list_warns_about_an_old_page_and_a_typed_state_the_plan_contradicts(toy, monkeypatch, capsys):
    plan(toy, ROWS)
    out = toy / "J.md"
    out.write_text("x", encoding="utf-8")
    old = time.time() - 3 * 3600
    os.utime(out, (old, old))
    job = dict(PLAN_CFG, out=str(out), repo=str(toy), stages=[{"id": "A", "title": "One", "row": "G1.1", "state": "todo"}])
    monkeypatch.setattr(cli, "load_jobs", lambda: {"j": job})
    assert cli.main(["list"]) == 0
    said = capsys.readouterr().out
    assert "OLD PAGE" in said and "WARNING: stage A typed todo, the plan or GitHub says done" in said


def test_a_row_that_calls_a_merged_or_closed_pull_request_unfinished_is_listed_never_marked_done(toy, monkeypatch):
    rows = {"A1": "PARTLY: PR 2050 (reserved names) GREEN, not merged / missing: release",
            "A2": "PARTLY: PR 2038 is open / missing: merge",
            "A3": "PARTLY: PR 7 merged; stage 2 open: rename everything",           # "open" is about stage 2, not PR 7
            "A4": "OPEN: job T-20260101-000000-abc123 running",
            "A5": "OPEN: job T-20260101-000000-def456 running",
            "A6": "DONE: PR 9 open", "A7": "PARTLY: PR 11 waits for CI"}
    monkeypatch.setattr(core, "pr_states", lambda repo, nums, facts=None: {2050: "MERGED", 2038: "OPEN", 7: "MERGED", 11: "CLOSED", 9: "MERGED"})
    monkeypatch.setattr(core, "job_ends", lambda ids: {"T-20260101-000000-abc123": "done"})
    got = {r["id"]: r["true"] for r in core.false_rows(rows, toy)}
    assert got == {"A1": "PR 2050 is merged", "A4": "job T-20260101-000000-abc123 ended (done)", "A7": "PR 11 is closed"}


def test_a_job_the_ledger_still_calls_started_is_never_called_over(monkeypatch):
    from fieldkit.lifecycle import tasks
    monkeypatch.setattr(tasks, "ledger", lambda: {"J": {"id": "J", "status": "started"}})
    monkeypatch.setattr(tasks, "ledger_files", lambda: [])
    monkeypatch.setattr(tasks, "is_live", lambda t, now, alive: False)
    assert core.job_ends(["J"]) == {}


def test_the_page_counts_the_words_out_of_date(toy, monkeypatch):
    plan(toy, dict(ROWS, **{"G1.2": "PARTLY: PR 5 is open"}))
    monkeypatch.setattr(core, "pr_states", lambda repo, nums, facts=None: {5: "MERGED"})
    assert "Words out of date: 1 plan rows" in core.write(PLAN_CFG, toy, toy / "R.md")


def test_the_rows_command_lists_and_leaves_the_keeper_a_file(toy, monkeypatch, capsys, tmp_path):
    plan(toy, {"A1": "PARTLY: PR 3 is open"})
    monkeypatch.setattr(core, "pr_states", lambda repo, nums, facts=None: {3: "MERGED"})
    monkeypatch.setattr(cli, "false_rows_file", lambda: tmp_path / "out" / "false_rows.json")
    assert cli.main(["rows", str(toy), "--write", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["rows"][0]["id"] == "A1" and json.loads((tmp_path / "out" / "false_rows.json").read_text())["rows"][0]["id"] == "A1"
    assert "PARTLY: PR 3 is open" in (toy / "docs/plan/rows/A1.md").read_text()          # a row is never edited


def test_the_five_minute_watch_refreshes_the_pages_by_itself(monkeypatch):
    from fieldkit import hog
    monkeypatch.setattr(cli, "tick", lambda *a, **k: [{"job": "j", "refreshed": True}])
    assert "roadmap: 1 page(s) refreshed" in hog._roadmap_pages()
    monkeypatch.setattr(cli, "tick", lambda *a, **k: [{"job": "j", "refreshed": False}])
    assert hog._roadmap_pages() == ""
    monkeypatch.setattr(cli, "tick", lambda *a, **k: 1 / 0)
    assert hog._roadmap_pages() == ""
