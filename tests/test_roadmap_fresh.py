"""G17.34 part 2: a stage reads the plan and GitHub; the whole plan in one line; an old page says so; false plan rows.
Mutation plan: tests/roadmap_fresh_mutations.yaml."""
import json
import os
import subprocess
import time

import pytest

from fieldkit.roadmap import cli, core

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

ROWS = {"G1.1": "DONE: shipped", "G1.2": "PARTLY: half", "G1.3": "OPEN: not started", "G1.4": "PARKED: later", "G1.5": "DROPPED: no"}
PLAN_CFG = {"name": "P", "language": "en", "sources": {"git": True, "plan_rows": True}}
CFG = {"name": "Toy", "language": "en", "sources": {"git": True}, "stages": [{"id": "A", "title": "Parse"}]}


def git(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)


@pytest.fixture(autouse=True)
def nothing_live(tmp_path_factory, monkeypatch):
    """No test here may read or write this computer's own state: 2026-12-22 one wrote a toy row over the keeper's real list."""
    d = tmp_path_factory.mktemp("state")
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(d / "lifecycle"))
    monkeypatch.setattr(core, "false_rows_file", lambda: d / "false_rows.json")
    return d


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
    assert "The whole plan: 1 of 3 done, 2 left, 1 closed today" in text       # the parked row is on no list (owner 2026-12-24)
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
    monkeypatch.setattr(core, "false_rows_file", lambda: tmp_path / "out" / "false_rows.json")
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
    assert "The whole plan: 1 of 3 done" in text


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

def test_an_unchanged_page_is_not_rebuilt_and_a_new_day_commit_or_definition_rebuilds(toy, builds):
    out = toy / "R.md"
    t0 = 1_800_000_000
    core.write(PLAN_CFG, toy, out, now=t0)
    assert len(builds) == 1 and "fp=" in out.read_text()
    core.write(PLAN_CFG, toy, out, now=t0 + 900)
    assert len(builds) == 1                                                      # same values: no model()
    assert time_str(t0 + 900) in out.read_text() and "ok=" + stamp(t0 + 900) in out.read_text()
    core.write(PLAN_CFG, toy, out, now=t0 + 86400 * 2)                           # a new local date
    assert len(builds) == 2
    git(toy, "commit", "-q", "--allow-empty", "-m", "second")
    assert "second" in core.write(PLAN_CFG, toy, out, now=t0 + 86400 * 2 + 5) and len(builds) == 3
    assert "ROADMAP: Q" in core.write(dict(PLAN_CFG, name="Q"), toy, out, now=t0 + 86400 * 2 + 9) and len(builds) == 4

def test_a_failed_or_unread_page_never_takes_the_shortcut(toy, monkeypatch, builds):
    out = toy / "R.md"
    plan(toy, {"A1": "PARTLY: PR 3 is open"})
    with monkeypatch.context() as m:
        unread(m)
        assert "fp=" not in core.write(PLAN_CFG, toy, out)                       # unread: no fingerprint, always rebuilt
    monkeypatch.setattr(core, "pr_read", lambda repo, n, facts=None: ({3: "OPEN"}, []))
    good = core.write(PLAN_CFG, toy, out)
    assert "fp=" in good and "prs=3 " in good and len(builds) == 2
    core.write(PLAN_CFG, toy, out)
    assert len(builds) == 2
    out.write_text(core.STALE_MARK + good, encoding="utf-8")
    core.write(PLAN_CFG, toy, out)
    assert len(builds) == 3

def test_a_merged_and_an_open_pull_request_in_one_clause(toy, monkeypatch):
    monkeypatch.setattr(core, "pr_read", lambda repo, n, facts=None: ({1: "MERGED", 2: "MERGED"}, []))
    assert [r["true"] for r in core.false_rows({"A": "PARTLY: PR 1 merged, PR 2 open"}, toy)] == ["PR 2 is merged"]


# ---- the third review (2026-12-22): a new "Updated" time only over values that were read again --------------------------

@pytest.fixture
def builds(monkeypatch):
    """One entry for each time the page is really built."""
    calls, real = [], core.model
    monkeypatch.setattr(core, "model", lambda *a: calls.append(1) or real(*a))
    return calls


@pytest.fixture
def hub(monkeypatch):
    """GitHub with pull requests the test changes; hub["down"] = True and it does not answer."""
    h, real = {"down": False, "prs": {}}, core._run

    def fake(args, cwd, timeout=20):
        if args[:2] == ["git", "remote"]:
            return "origin\n"
        if args[0] != "gh":
            return real(args, cwd, timeout)
        if h["down"] or args[2] != "list":
            raise core.SourceError("no answer")
        return json.dumps([{"number": n, "title": f"work {n}", "state": s, "headRefName": "b", "url": "u"} for n, s in h["prs"].items()])

    def api(repo):
        raise core.SourceError("no network")
    monkeypatch.setattr(core, "_run", fake)
    monkeypatch.setattr(core, "_prs_by_api", api)
    return h


def job(ident, title, status="started", **more):
    from fieldkit.lifecycle import tasks
    with open(tasks.ledger_path(), "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": ident, "title": title, "status": status, "at": time.strftime("%Y-%m-%d %H:%M:%S"), **more}) + "\n")


@pytest.fixture
def dead(monkeypatch):
    """Every started job has its process, until the test puts its id in this set."""
    from fieldkit.lifecycle import tasks
    gone = set()
    monkeypatch.setattr(tasks, "is_live", lambda t, now, alive: t.get("status") == "started" and t["id"] not in gone)
    return gone


def again(cfg, toy, builds):
    """Build, then refresh with nothing changed: that must take the shortcut, or the test proves nothing. -> the next refresh."""
    out = toy / "R.md"
    core.write(cfg, toy, out)
    core.write(cfg, toy, out)
    assert len(builds) == 1
    return lambda: core.write(cfg, toy, out)


def test_a_pull_request_of_the_list_changes_the_page(toy, hub, builds):
    hub["prs"] = {3: "OPEN"}
    refresh = again(dict(CFG, sources={"git": False, "github": "auto"}), toy, builds)
    hub["prs"][3] = "MERGED"
    assert "| [3](u) | merged |" in refresh()
    hub["prs"][4] = "OPEN"
    assert "work 4" in refresh()


def test_a_pull_request_only_a_stage_names_changes_the_page(toy, monkeypatch, builds):
    seen = {3: "OPEN"}
    monkeypatch.setattr(core, "pr_read", lambda repo, n, facts=None: (dict(seen), []))
    refresh = again(dict(CFG, stages=[{"id": "A", "title": "One", "pr": 3}]), toy, builds)
    seen[3] = "MERGED"
    assert "| A. One | DONE |" in refresh()


def test_a_pull_request_only_a_row_names_changes_the_page(toy, monkeypatch, builds):
    seen = {5: "OPEN"}
    monkeypatch.setattr(core, "pr_read", lambda repo, n, facts=None: (dict(seen), []))
    plan(toy, {"G1.2": "PARTLY: PR 5 is open"})
    refresh = again(PLAN_CFG, toy, builds)
    seen[5] = "MERGED"
    assert "Words out of date: 1 plan rows" in refresh()


def test_a_job_only_a_row_names_changes_the_page(toy, builds, dead):
    plan(toy, {"G1.2": "PARTLY: job T-20260101-000000-abc123 running"})
    job("T-20260101-000000-abc123", "x")
    refresh = again(PLAN_CFG, toy, builds)
    job("T-20260101-000000-abc123", "x", "done")
    assert "Words out of date: 1 plan rows" in refresh()


def test_a_started_a_dead_and_a_waiting_job_change_the_page(toy, monkeypatch, builds, dead):
    from fieldkit.lifecycle import waiting
    line = []
    monkeypatch.setattr(waiting, "items", lambda: line)
    job("T-1", "first job")
    refresh = again(dict(CFG, sources={"git": True, "running": True}), toy, builds)
    job("T-2", "second job")
    assert "Working right now: 2" in refresh()
    dead.add("T-1")                                                              # its process is gone, the ledger says nothing
    assert "first job" not in refresh()
    line.append({"title": "third job"})
    assert "waiting for a place: third job" in refresh()


def test_the_state_of_a_named_job_changes_the_page(toy, monkeypatch, builds, nothing_live):
    from fieldkit.core import settings
    monkeypatch.setattr(settings, "state_root", lambda *a: nothing_live)
    f = nothing_live / "state" / "jobs" / "J1" / "state.json"
    f.parent.mkdir(parents=True)
    f.write_text('{"status": "building"}')
    refresh = again(dict(CFG, sources={"git": True, "jobs": ["J1"]}), toy, builds)
    f.write_text('{"status": "shipped"}')
    assert "J1: shipped" in refresh()


def test_a_parity_file_and_a_done_when_file_change_the_page(toy, builds):
    f = toy / "p.yaml"
    f.write_text("commands: {a: {entries: [{status: todo}, {status: todo}]}}")
    cfg = dict(CFG, sources={"git": True, "parity": {"file": "p.yaml"}},
               stages=[{"id": "A", "title": "One", "done_when": {"file": "made.txt"}}])
    refresh = again(cfg, toy, builds)
    f.write_text("commands: {a: {entries: [{status: done}, {status: todo}]}}")
    assert "1/2" in refresh()
    (toy / "made.txt").write_text("x")
    assert "| A. One | DONE |" in refresh()


def test_plan_rows_in_the_folder_change_the_page(toy, builds):
    plan(toy, ROWS)
    git(toy, "update-ref", "-d", "refs/remotes/origin/main")
    refresh = again(PLAN_CFG, toy, builds)
    (toy / "docs/plan/rows/G1.3.md").write_text("---\nstate: DONE: now it is\nplan: x\n---\nt\n", encoding="utf-8")
    assert "The whole plan: 2 of 3 done" in refresh()


def test_the_roadmaps_file_changes_the_page(toy, monkeypatch, builds, nothing_live):
    f = nothing_live / "roadmaps.yaml"
    f.write_text(f"jobs: {{j: {{name: Old, language: en, repo: '{toy.as_posix()}', out: '{(toy / 'J.md').as_posix()}', sources: {{git: true}}}}}}")
    monkeypatch.setattr(cli, "state_file", lambda: f)
    cli.tick(force=True)
    cli.tick(force=True)
    assert len(builds) == 1
    f.write_text(f.read_text().replace("Old", "New"))
    cli.tick(force=True)
    assert "ROADMAP: New" in (toy / "J.md").read_text(encoding="utf-8")


def test_github_down_is_said_never_frozen_and_the_list_comes_back(toy, hub, builds):
    hub.update(down=True, prs={3: "OPEN"})
    cfg, out = dict(CFG, sources={"git": True, "github": "auto"}), toy / "R.md"
    page = core.write(cfg, toy, out)
    assert "GitHub did not answer now" in page and "fp=" not in page
    hub["down"] = False
    assert "work 3" in core.write(cfg, toy, out)
    hub["down"] = True
    assert "GitHub did not answer now" in core.write(cfg, toy, out)              # a good page is not kept as if it were read


def test_a_plan_that_origin_main_has_but_git_did_not_read_is_not_frozen(toy, monkeypatch):
    plan(toy, ROWS)
    for name, answer in (("_git_blobs", {}), ("_closed_today", None)):
        with monkeypatch.context() as m:
            m.setattr(core, name, lambda *a: answer)
            assert "fp=" not in core.write(PLAN_CFG, toy, toy / "R.md"), name
    assert "fp=" in core.write(PLAN_CFG, toy, toy / "R.md")


# ---- a row can be OPEN while a job works on it ----------------------------------------------------------------------------

@pytest.mark.parametrize("entry,state", [
    ({"title": "[L15-WIN] G17.3: the work"}, "doing"),
    ({"title": "no code here", "plan": "G17.3"}, "doing"),
    ({"title": "keeper", "brief": "C:/x/row-G17.3-G17.5.md"}, "doing"),
    ({"title": "G17.3: the work", "status": "done"}, "todo"),                    # ended
    ({"title": "G17.34: another row", "plan": "G17.34"}, "todo"),                # a code that only begins the same
    ({"title": "G17.3-rules-agents: another row"}, "todo"),
    ({"title": "something else"}, "todo")])
def test_an_open_row_with_a_live_job_is_in_progress(toy, dead, entry, state):
    plan(toy, {"G17.3": "OPEN", "G17.4": "DONE: x"})
    job("T-1", **entry)
    m = core.model(dict(PLAN_CFG, stages=[{"id": "A", "title": "One", "row": "G17.3"}, {"id": "B", "title": "Two", "row": "G17.4"}]), toy)
    assert [s["_state"] for s in m["stages"]] == [state, "done"]


def test_a_job_on_a_done_row_does_not_open_it_again(toy, dead):
    plan(toy, {"G17.4": "DONE: x"})
    job("T-1", "G17.4: once more")
    assert core.model(dict(PLAN_CFG, stages=[{"title": "Two", "row": "G17.4"}]), toy)["stages"][0]["_state"] == "done"


def test_the_job_of_a_row_changes_the_page_with_no_running_source(toy, builds, dead):
    plan(toy, {"G17.3": "OPEN"})
    refresh = again(dict(PLAN_CFG, stages=[{"id": "A", "title": "One", "row": "G17.3"}]), toy, builds)
    job("T-1", "G17.3: the work")
    assert "| A. One | IN PROGRESS |" in refresh()
    dead.add("T-1")
    assert "| A. One | NOT STARTED |" in refresh()


def test_not_started_is_not_confirmed_when_the_ledger_cannot_be_read(toy):
    from fieldkit.lifecycle import tasks
    plan(toy, {"G17.3": "OPEN"})
    tasks.ledger_path().mkdir(parents=True)                                      # there, and not readable as a file
    page = core.write(dict(PLAN_CFG, stages=[{"id": "A", "title": "One", "row": "G17.3"}]), toy, toy / "R.md")
    assert "NOT STARTED (not confirmed)" in page and "fp=" not in page


def test_a_stage_with_only_its_first_row_read_is_not_derived():
    st = {"row": ["G1.1", "G1.2"]}
    assert core.derived_state(st, {"rows": {"G1.1": "DONE: x"}}) is None


def test_a_pull_request_that_could_not_be_read_is_listed_as_unread(toy, monkeypatch):
    def boom(*a, **k):
        raise OSError("no gh")
    monkeypatch.setattr(core, "_run", boom)
    got, unread_nums = core.pr_read(toy, [7, 8], {"pr_all": {7: "MERGED"}})
    assert got == {7: "MERGED"} and unread_nums == [8]


def test_the_first_status_word_after_the_number_is_the_claim():
    from fieldkit.roadmap import core
    assert core.pr_numbers("PR 7 merged, its checks were green", unfinished=True) == []
    assert core.pr_numbers("PR 7 green, not merged", unfinished=True) == [7]


class Hub:
    """GitHub that notes each question: `fields` answers the short one, `whole` the pages of full records."""

    def __init__(self, fields=None, whole=()):
        self.fields, self.whole, self.asked = fields, list(whole), []

    def json(self, *args):
        self.asked.append(args)
        if args[1] == "graphql":
            return (self.fields(args), "") if self.fields else (None, "HTTP 401")
        return (self.whole.pop(0), "") if self.whole else (None, "HTTP 500")


def ask_hub(monkeypatch, hub):
    from fieldkit.github import ghcore
    monkeypatch.setattr(core, "_run", lambda *a, **k: "https://github.com/some/toy.git\n")
    monkeypatch.setattr(ghcore, "reader", lambda: hub)
    return core._prs_by_api("toy")


def five(n, state="OPEN"):
    return {"number": n, "title": f"work {n}", "headRefName": "b", "url": "u", "state": state}


def page_of(nodes, more):
    return {"data": {"repository": {"pullRequests": {"nodes": nodes, "pageInfo": {"hasNextPage": more, "endCursor": "C1"}}}}}


def test_the_list_is_asked_for_with_the_five_fields_only(monkeypatch):
    """2026-12-30: 200 whole records were read for five things each: 18 to 26 MB more at the peak of a round."""
    hub = Hub(lambda a: page_of([five(1, "MERGED")], False) if "after=C1" in a else page_of([five(2)], True))
    assert ask_hub(monkeypatch, hub) == [five(2), five(1, "MERGED")]
    assert [a[1] for a in hub.asked] == ["graphql", "graphql"], "no whole record is read"


@pytest.mark.parametrize("answer", [None, lambda a: {"errors": [{"message": "no"}], "data": {"repository": None}},
                                    lambda a: dict(page_of([five(9)], False), errors=[{"message": "cut"}])])
def test_without_a_whole_short_answer_the_open_door_is_used(monkeypatch, answer):
    record = {"number": 3, "title": "work 3", "head": {"ref": "b"}, "html_url": "u", "state": "closed", "merged_at": "2026"}
    assert ask_hub(monkeypatch, Hub(answer, [[record]])) == [five(3, "MERGED")]
