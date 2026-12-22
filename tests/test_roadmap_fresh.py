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
    monkeypatch.setattr(core, "pr_read", lambda repo, nums, facts=None: ({1: "MERGED", 2: "MERGED", 3: "OPEN", 4: "CLOSED"}, []))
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
    assert "The whole plan: 1 of 4 done, 3 left (2 to do, 1 parked), 1 closed today" in text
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
    monkeypatch.setattr(core, "pr_read", lambda repo, nums, facts=None: ({2050: "MERGED", 2038: "OPEN", 7: "MERGED", 11: "CLOSED", 9: "MERGED"}, []))
    monkeypatch.setattr(core, "job_read", lambda ids: ({"T-20260101-000000-abc123": "done"}, []))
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
    monkeypatch.setattr(core, "pr_read", lambda repo, nums, facts=None: ({5: "MERGED"}, []))
    assert "Words out of date: 1 plan rows" in core.write(PLAN_CFG, toy, toy / "R.md")


def test_the_rows_command_lists_and_leaves_the_keeper_a_file(toy, monkeypatch, capsys, tmp_path):
    plan(toy, {"A1": "PARTLY: PR 3 is open"})
    monkeypatch.setattr(core, "pr_read", lambda repo, nums, facts=None: ({3: "MERGED"}, []))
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


# ---- the review's three mistakes (2026-12-22) ---------------------------------------------------------------------------

def test_a_row_that_already_says_closed_or_merged_is_never_called_false(monkeypatch, toy):
    rows = {"G16.5": "PARTLY: PR 2016 closed (its CI was red); the entries are on main / missing: an owner yes",
            "B1": "PARTLY: PR 7 is not merged / missing: merge",
            "B2": "PARTLY: PR 8 (a) open and GREEN, not merged",
            "B3": "PARTLY: PR 5 closed; PR 6 open",
            "B4": "PARTLY: PR 9 merged (all green)"}
    monkeypatch.setattr(core, "pr_read", lambda repo, nums, facts=None: ({2016: "CLOSED", 7: "MERGED", 8: "CLOSED", 5: "CLOSED", 6: "CLOSED", 9: "MERGED"}, []))
    got = {r["id"]: r["true"] for r in core.false_rows(rows, toy)}
    assert got == {"B1": "PR 7 is merged", "B2": "PR 8 is closed", "B3": "PR 6 is closed"}


def test_a_repo_with_plan_rows_shows_the_plan_line_with_no_plan_rows_source(toy):
    plan(toy, ROWS)
    text = core.write({"name": "P", "language": "en", "sources": {"git": False}, "stages": []}, toy, toy / "R.md")
    assert "The whole plan: 1 of 4 done" in text


def test_the_real_refresh_leaves_the_false_rows_for_the_keeper(toy, monkeypatch, tmp_path):
    plan(toy, {"A1": "PARTLY: PR 3 is open"})
    monkeypatch.setattr(core, "pr_read", lambda repo, nums, facts=None: ({3: "MERGED"}, []))
    monkeypatch.setattr(core, "false_rows_file", lambda: tmp_path / "s" / "false_rows.json")
    monkeypatch.setattr(cli, "load_jobs", lambda: {"j": dict(PLAN_CFG, out=str(toy / "J.md"), repo=str(toy))})
    cli.tick(force=True)
    assert json.loads((tmp_path / "s" / "false_rows.json").read_text())["rows"][0]["id"] == "A1"


def test_the_keeper_takes_listed_rows_first_and_a_missing_file_changes_nothing(monkeypatch, tmp_path):
    from fieldkit.lifecycle import keeper
    from test_slotfill import CFG as KCFG, NOW, STATUS, SlotFake
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "_pause", lambda: None)
    rows = "".join(f"| R{i} | Fieldkit | TODO | {i} | Row {i} |\n" for i in range(1, 4))
    f = tmp_path / "false_rows.json"
    monkeypatch.setattr(core, "false_rows_file", lambda: f)
    for listed, first in ((None, "row-R1.md"), ("R3", "row-R3.md")):
        (tmp_path / (listed or "none")).mkdir()
        env = SlotFake(tmp_path / (listed or "none"))
        env.status.write_text(STATUS.split("| E10")[0] + rows, encoding="utf-8")
        if listed:
            f.write_text(json.dumps({"rows": [{"id": listed}]}), encoding="utf-8")
        keeper.tick(env, KCFG, NOW)
        assert [b.name for b, _ in env.started] == [first]
        if listed:
            assert env.started[0][1]["model"] == "haiku"

# ---- the second review (2026-12-22): could not read is not "nothing wrong"; merged is not unfinished; cost ---------------

def unread(monkeypatch):
    monkeypatch.setattr(core, "pr_read", lambda repo, n, facts=None: ({}, sorted(n)))
    monkeypatch.setattr(core, "job_read", lambda ids: ({}, sorted(ids)))

def test_all_unread_is_not_zero_rows(toy, monkeypatch, capsys):
    plan(toy, {"A1": "PARTLY: PR 3 is open"})
    unread(monkeypatch)
    c = core.check_rows({"A1": "PARTLY: PR 3 is open"}, toy)
    assert c["rows"] == [] and c["unread_prs"] == [3] and c["unread_rows"] == ["A1"]
    assert cli.main(["rows", str(toy), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["unread_prs"] == [3]
    assert "1 could not be checked" in core.write(PLAN_CFG, toy, toy / "R.md")

def test_some_unread_lists_the_read_and_counts_the_rest(toy, monkeypatch):
    monkeypatch.setattr(core, "pr_read", lambda repo, n, facts=None: ({3: "MERGED"}, [4]))
    c = core.check_rows({"A": "PARTLY: PR 3 is open", "B": "PARTLY: PR 4 is open"}, toy)
    assert [r["id"] for r in c["rows"]] == ["A"] and c["unread_prs"] == [4] and c["unread_rows"] == ["B"]

def test_true_zero_says_nothing_could_not_be_checked(toy, monkeypatch):
    monkeypatch.setattr(core, "pr_read", lambda repo, n, facts=None: ({3: "OPEN"}, []))
    plan(toy, {"A": "PARTLY: PR 3 is open"})
    c = core.check_rows({"A": "PARTLY: PR 3 is open"}, toy)
    assert c["rows"] == [] and c["unread_prs"] == [] and "could not be checked" not in core.write(PLAN_CFG, toy, toy / "R.md")

def test_an_unread_job_is_unread_not_running(monkeypatch):
    from fieldkit.lifecycle import tasks
    monkeypatch.setattr(tasks, "ledger", lambda: {})
    monkeypatch.setattr(tasks, "ledger_files", lambda: [])
    assert core.job_read(["J"]) == ({}, ["J"])
    monkeypatch.setattr(tasks, "ledger", lambda: 1 / 0)
    assert core.job_read(["J"]) == ({}, ["J"])

def test_the_keeper_keeps_the_last_good_entry_for_what_could_not_be_read(toy, monkeypatch, tmp_path):
    f = tmp_path / "false_rows.json"
    monkeypatch.setattr(core, "false_rows_file", lambda: f)
    f.write_text(json.dumps({"rows": [{"id": "A1", "state": "x", "true": "PR 3 is merged"}, {"id": "Z", "true": "old"}]}))
    core.leave_false_rows({"false_rows": [], "unread": {"rows": ["A1"]}})
    assert [r["id"] for r in json.loads(f.read_text())["rows"]] == ["A1"]          # A1 unread: kept; Z read and fine: gone
    core.leave_false_rows({"false_rows": [], "unread": {"rows": []}})
    assert json.loads(f.read_text())["rows"] == []                                   # a true zero does empty it

def test_a_stage_is_never_done_from_a_pull_request_that_was_not_read(toy, monkeypatch):
    unread(monkeypatch)
    cfg = {"name": "T", "language": "en", "sources": {"git": True}, "stages": [{"id": "A", "title": "x", "pr": 3, "state": "done"}]}
    m = core.model(cfg, toy)
    assert m["stages"][0]["_unconfirmed"] and m["clash"] == [] and m["unread"]["stages"] == ["A"]
    assert "(not confirmed)" in "\n".join(core.render(m, "en"))

def test_two_pull_requests_with_one_unread_are_not_done():
    st = {"pr": [1, 2]}
    assert core.derived_state(st, {"pr_seen": {1: "MERGED"}}) is None
    assert core.derived_state(st, {"pr_seen": {1: "MERGED", 2: "MERGED"}}) == "done"

def test_a_missing_first_row_neither_raises_nor_gives_done():
    st = {"row": ["MISSING", "G1.2"]}
    assert core.derived_state(st, {"rows": {"G1.2": "PARTLY: x"}}) is None
    assert core.derived_state(st, {"rows": {"G1.2": "DONE: x", "MISSING": "DONE: y"}}) == "done"

def test_the_exact_row_that_says_merged_is_not_listed(monkeypatch, toy):
    rows = {"G17.55": "PARTLY: built and merged (PR 2418, CI green for eea81a13da) / missing: a proof",
            "N": "PARTLY: not merged (PR 7, CI green)",
            "M": "PARTLY: PR 5 merged; PR 6 open"}
    monkeypatch.setattr(core, "pr_read", lambda repo, nums, facts=None: ({2418: "MERGED", 7: "MERGED", 5: "MERGED", 6: "MERGED"}, []))
    assert {r["id"]: r["true"] for r in core.false_rows(rows, toy)} == {"N": "PR 7 is merged", "M": "PR 6 is merged"}

def time_str(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))

def stamp(t):
    return time.strftime("%Y-%m-%d_%H:%M", time.localtime(t))

def test_an_unchanged_page_is_not_rebuilt_and_each_changed_input_rebuilds(toy, monkeypatch):
    out = toy / "R.md"
    calls = []
    real = core.model
    monkeypatch.setattr(core, "model", lambda c, r: calls.append(1) or real(c, r))
    t0 = 1_800_000_000
    core.write(PLAN_CFG, toy, out, now=t0)
    assert len(calls) == 1 and "fp=" in out.read_text()
    core.write(PLAN_CFG, toy, out, now=t0 + 900)
    assert len(calls) == 1                                                       # same inputs: no model()
    assert time_str(t0 + 900) in out.read_text() and "ok=" + stamp(t0 + 900) in out.read_text()
    core.write(PLAN_CFG, toy, out, now=t0 + 86400 * 2)                           # a new local date
    assert len(calls) == 2
    (toy / "b.txt").write_text("y")
    git(toy, "add", ".")
    git(toy, "commit", "-qm", "second")
    core.write(PLAN_CFG, toy, out, now=t0 + 86400 * 2 + 5)                       # a new commit
    assert len(calls) == 3
    core.write(dict(PLAN_CFG, name="Q"), toy, out, now=t0 + 86400 * 2 + 9)       # another definition
    assert len(calls) == 4

def test_a_failed_or_unread_page_never_takes_the_shortcut(toy, monkeypatch):
    out = toy / "R.md"
    unread(monkeypatch)
    plan(toy, {"A1": "PARTLY: PR 3 is open"})
    core.write(PLAN_CFG, toy, out, now=1_800_000_000)
    assert "fp=" not in out.read_text()                                          # unread: no fingerprint, always rebuilt
    out.write_text("x <!-- fk-roadmap stale --> <!-- fk-roadmap fp=abc -->")
    assert core._same_page(out, "abc", PLAN_CFG, "en", 1) == ""
