"""fieldkit roadmap (G17.34): a stage changes and the page changes; a missing source shows the warning line; any project.
Mutation plan: tests/roadmap_mutations.yaml."""
import json
import mmap
import os
import re
import subprocess
import time

import pytest
import yaml

from fieldkit.core import uilang
from fieldkit.desk import finder
from fieldkit.roadmap import cli, core

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

CFG = {"name": "Toy", "language": "en", "sources": {"git": True}, "stages": [
    {"id": "A", "title": "Parse", "done_when": {"commit": "parse"}},
    {"id": "B", "title": "Render", "doing_when": {"file": "render.txt"}},
    {"id": "C", "title": "Ship"}]}


def git(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def toy(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("x")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "first thing")
    return tmp_path


def test_a_stage_changes_and_the_page_changes(toy):
    out = toy / "R.md"
    before = core.write(CFG, toy, out)
    assert "| A. Parse | NOT STARTED |" in before and "0/3" in before
    (toy / "b.txt").write_text("y")
    git(toy, "add", ".")
    git(toy, "commit", "-qm", "parse works")
    (toy / "render.txt").write_text("z")
    after = core.write(CFG, toy, out)
    assert "| A. Parse | DONE |" in after and "| B. Render | IN PROGRESS |" in after and "1/3" in after
    assert before != after and "1. Render" in after and "1. Parse" not in after


def test_explicit_state_wins_over_a_rule(toy):
    cfg = dict(CFG, stages=[{"title": "Parse", "state": "todo", "done_when": {"commit": "first"}}])
    assert "NOT STARTED" in core.write(cfg, toy, toy / "R.md")


def test_a_missing_source_shows_the_warning_line_and_never_a_fresh_looking_page(toy):
    out = toy / "R.md"
    first = core.write(CFG, toy, out)
    assert "NOT REFRESHED" not in first
    stamp = core.last_ok(out)
    assert stamp
    bad = core.write(dict(CFG, sources={"git": True, "parity": {"file": "nope.yaml"}}), toy, out)
    assert bad.splitlines()[0].startswith("NOT REFRESHED since " + stamp) and "nope.yaml" in bad.splitlines()[0]
    assert core.last_ok(out) == stamp                 # a failed refresh never moves the "last good" time


def test_a_page_somebody_has_open_is_still_refreshed(toy, monkeypatch):
    out = toy / "R.md"
    out.write_text("old page " * 500, encoding="utf-8")
    def held(*a):
        raise PermissionError(5, "Access is denied")
    monkeypatch.setattr(core.os, "replace", held)
    with open(out, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ):       # held as a real reader holds it
        core.write(CFG, toy, out)
    page = out.read_text(encoding="utf-8")
    assert "# ROADMAP: Toy" in page and "old page" not in page and not (toy / "R.md.tmp").exists()


def test_never_refreshed_says_never(toy):
    cfg = dict(CFG, sources={"parity": {"file": "nope.yaml"}})
    assert core.write(cfg, toy, toy / "N.md").startswith("NOT REFRESHED since never")


def test_a_crash_in_the_build_keeps_the_old_page_under_one_warning_line(toy, monkeypatch):
    out = toy / "R.md"
    core.write(CFG, toy, out)
    git(toy, "commit", "-q", "--allow-empty", "-m", "something new")      # a real input changed: a rebuild is due
    monkeypatch.setattr(core, "model", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    bad = core.write(CFG, toy, out)
    assert bad.startswith("NOT REFRESHED since ") and "boom" in bad.splitlines()[0] and "# ROADMAP: Toy" in bad
    assert core.write(CFG, toy, out).count("NOT REFRESHED") == 1      # a second failure does not pile lines up
    monkeypatch.undo()
    assert "NOT REFRESHED" not in core.write(CFG, toy, out)


def test_language_from_the_setting(toy):
    assert "Etape" in core.write(dict(CFG, language="ro"), toy, toy / "ro.md")
    assert core.language({}, env={"FK_LANG": "ro"}) == "ro"
    assert core.language({"language": "en"}, env={"FK_LANG": "ro"}) == "en"


def test_every_language_says_every_word_with_the_same_blanks():
    table = yaml.safe_load(core.WORDS.read_text(encoding="utf-8"))
    assert set(table) == set(uilang.LANGUAGES) == {"en", "es", "it", "pt", "ro"}
    for lang, said in table.items():
        assert set(said) == set(table["en"]), lang
        for key, text in said.items():
            assert sorted(re.findall(r"{\w+}", text)) == sorted(re.findall(r"{\w+}", table["en"][key])), (lang, key)


@pytest.fixture
def nobody_chose(toy, monkeypatch):
    from fieldkit.core import settings
    for k in ("FIELDKIT_LANG", "FK_LANG", "FIELDKIT_LANG_DEFAULT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(settings, "local_settings", lambda *a, **k: {})
    monkeypatch.setattr(finder, "home", lambda: toy / "home")
    monkeypatch.setenv("LANG", "es_ES")                    # the computer's language decides nothing
    return {k: v for k, v in CFG.items() if k != "language"}


@pytest.mark.parametrize("typed,page", [
    ("", "NOT STARTED"), ("1", "NOT STARTED"), ("2", "SIN EMPEZAR"), ("3", "NON INIZIATO"), ("4", "POR COMEÇAR"),
    ("5", "NEÎNCEPUT"), ("pt_BR", "POR COMEÇAR")])
def test_the_answer_is_kept_and_the_page_speaks_it(toy, nobody_chose, typed, page):
    assert uilang.chosen() == ""
    uilang.ask(read=lambda q: typed, say=lambda s: None)
    assert uilang.chosen()                                   # kept: the question never comes back
    assert page in core.write(nobody_chose, toy, toy / "R.md")


def test_a_wrong_answer_is_asked_again_and_ctrl_c_keeps_nothing(toy, nobody_chose):
    said, typed = [], iter(["9", "ast", "rom_RO", "3"])
    assert uilang.ask(read=lambda q: next(typed), say=said.append) == "it"
    assert sum("from 1 to 5" in s for s in said) == 3        # no dialect is taken for one of the five
    uilang.saved().unlink()
    def leave(q):
        raise KeyboardInterrupt
    assert uilang.ask(read=leave, say=said.append) == "en" and uilang.chosen() == ""


def test_only_a_person_is_asked_and_only_once(toy, nobody_chose, monkeypatch, capsys):
    from fieldkit import review
    asked = []
    monkeypatch.setattr(uilang, "ask", lambda: asked.append(1) or uilang.save("es"))
    monkeypatch.setattr(review, "can_ask", lambda: False)
    assert cli.main([str(toy)]) == 0
    assert not asked and "Where we stand" in capsys.readouterr().out     # a Spanish computer, no choice: English
    monkeypatch.setattr(review, "can_ask", lambda: True)
    assert cli.main([str(toy), "--json"]) == 0 and not asked
    capsys.readouterr()
    assert cli.main([str(toy)]) == 0 and cli.main([str(toy)]) == 0
    assert asked == [1] and "Dónde estamos" in capsys.readouterr().out


def test_the_language_can_be_changed_later(toy, nobody_chose, capsys):
    assert cli.main(["language", "it"]) == 0 and uilang.pick() == "it"
    assert cli.main(["language", "de"]) == 1 and uilang.pick() == "it"
    assert "Nothing was changed" in capsys.readouterr().out


def test_stranger_project_no_fieldkit_no_github_no_network(tmp_path, monkeypatch):
    """A folder with only a README checklist and no git: init guesses, the page is sensible, nothing crashes."""
    monkeypatch.setenv("FK_LANG", "en")
    (tmp_path / "README.md").write_text("# Toy\n- [x] design\n- [ ] build\n- [ ] ship\n")
    r = cli.init(tmp_path)
    assert r["made"] and r["from"] == "README.md"
    cfg = yaml.safe_load((tmp_path / "roadmap.yaml").read_text())
    assert [s["state"] for s in cfg["stages"]] == ["done", "todo", "todo"]
    assert cli.main(["--write", str(tmp_path)]) == 0
    text = (tmp_path / "ROADMAP.md").read_text(encoding="utf-8")
    assert "| design | DONE |" in text and "1/3" in text and "NOT REFRESHED" not in text
    assert "not used" in text                           # git / github / plan rows: one plain line each, no crash
    assert not cli.init(tmp_path)["made"]               # a second init leaves a hand-edited file alone


def test_init_with_nothing_makes_three_empty_stages(tmp_path):
    cli.init(tmp_path)
    assert [s["state"] for s in yaml.safe_load((tmp_path / "roadmap.yaml").read_text())["stages"]] == ["todo"] * 3


def test_init_readme_heading_is_not_a_stage(tmp_path):
    # a stranger's README: the heading "## TODO" names the list; only the checklist lines are stages
    (tmp_path / "README.md").write_text("# My app\n\n## TODO\n- [x] make the window\n- [ ] save files\n"
                                        "TODO: print\n", encoding="utf-8")
    stages, where = cli.guess_stages(tmp_path)
    assert where == "README.md"
    assert [(s["title"], s["state"]) for s in stages] == [("make the window", "done"), ("save files", "todo"),
                                                          ("print", "todo")]


def test_init_reads_fieldkit_plan_rows(tmp_path):
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (rows / "G1.1.md").write_text("---\nstate: DONE (PR 1)\nplan: docs/P53-ACTION-PLAN.md\n---\nfirst\n")
    (rows / "G1.2.md").write_text("---\nstate: OPEN\nplan: docs/P53-ACTION-PLAN.md\n---\nsecond\n")
    stages, where = cli.guess_stages(tmp_path)
    assert where == "plan rows" and {s["id"]: s["state"] for s in stages} == {"G1.1": "done", "G1.2": "todo"}


def test_a_project_with_github_pull_requests(toy, monkeypatch):
    prs = [{"number": 7, "title": "G9 parse works", "state": "MERGED", "headRefName": "feat/x", "url": "u7"},
           {"number": 8, "title": "G9 render", "state": "OPEN", "headRefName": "feat/y", "url": "u8"}]
    real = core._run

    def fake(args, cwd, timeout=20):
        if args[:2] == ["gh", "pr"]:
            return json.dumps(prs)
        if args[:2] == ["git", "remote"]:
            return "origin\n"
        return real(args, cwd, timeout)
    monkeypatch.setattr(core, "_run", fake)
    cfg = dict(CFG, sources={"git": True, "github": "auto"},
               stages=[{"title": "Parse", "done_when": {"pr_merged": "parse"}},
                       {"title": "Render", "doing_when": {"pr_open": "render"}}])
    text = core.write(cfg, toy, toy / "G.md")
    assert "| Parse | DONE |" in text and "| Render | IN PROGRESS |" in text and "[8](u8)" in text


def test_the_states_of_the_plan_are_read_with_one_text_in_memory_at_a_time(toy, monkeypatch):
    """2026-12-30: the texts of 318 rows were held at once for one word of each, in every round that wrote a page."""
    from fieldkit import planrows
    from memhelp import peak
    rows = toy / planrows.FOLDER
    rows.mkdir(parents=True)
    for n in range(40):
        (rows / f"G1.{n}.md").write_text(f"---\nstate: {'DONE' if n % 2 else 'OPEN'}\nplan: p\n---\n" + "long text\n" * 5000)
    (rows / "G2.1.md").write_text("no state here")
    git(toy, "add", ".")
    git(toy, "commit", "-qm", "rows")
    mine = planrows.private_dir(toy)
    mine.mkdir(parents=True, exist_ok=True)
    for name in ("P1.1", "G1.1"):                       # G1.1 is on main too: main wins
        (mine / f"{name}.md").write_text("---\nstate: PARKED\nplan: p\n---\nmine\n")
    got, opened, real = [], [], planrows._rows
    monkeypatch.setattr(planrows, "_rows", lambda found: real([opened.append(f) or f for f in found]))
    assert peak(lambda: got.append(core.rows_at(toy, "HEAD")), 700_000) < 700_000      # 50 KB a row, 2 MB in all
    states, where = got[-1]
    assert where == "HEAD" and states == {**{f"G1.{n}": "DONE" if n % 2 else "OPEN" for n in range(40)}, "P1.1": "PARKED"}
    assert [f[1] for f in opened] and all(f[2] for f in opened), "a public row is read from main only, not from the folder too"
    assert set(planrows.private_rows(toy)) == {"P1.1"}


def test_a_file_git_does_not_have_moves_no_answer_to_the_next_one(toy):
    assert core._git_blobs(toy, "HEAD", ["none.txt", "a.txt", "gone.txt", "a.txt"]) == {"a.txt": "x"}
    assert core._git_blobs(toy, "HEAD", ["a.txt"], lambda path, text: (path, len(text))) == {"a.txt": ("a.txt", 1)}


def test_parity_source_counts_moved_pieces(toy):
    (toy / "parity.yaml").write_text(yaml.safe_dump(
        {"commands": {"a": {"wave": 1, "entries": [{"status": "rust"}, {"status": "py"}]}}}))
    cfg = dict(CFG, sources={"git": True, "parity": {"file": "parity.yaml", "done_status": "rust", "waves": {1: "costs"}}})
    text = core.write(cfg, toy, toy / "P.md")
    assert "1/2" in text and "costs: 1 / 2" in text

def test_pieces_kept_by_decision_are_not_work_that_is_left(toy):
    (toy / "parity.yaml").write_text(yaml.safe_dump(
        {"commands": {"a": {"wave": 1, "entries": [{"status": "rust"}, {"status": "gap"}, {"status": "keep"}, {"status": "keep"}]}}}))
    src = {"file": "parity.yaml", "done_status": "rust", "waves": {1: "costs"}}
    text = core.write(dict(CFG, sources={"git": True, "parity": dict(src, kept_status="keep")}), toy, toy / "P.md")
    assert "1/2" in text and "costs: 1 / 2" in text and "2 more stay as they are by decision" in text
    text = core.write(dict(CFG, sources={"git": True, "parity": src}), toy, toy / "P2.md")
    assert "1/4" in text and "by decision" not in text


def test_keeper_tick_refreshes_at_most_every_15_minutes(toy):
    out = toy / "J.md"
    jobs = {"j": dict(CFG, out=str(out), repo=str(toy))}
    t0 = time.time()
    assert cli.tick(now=t0, jobs=jobs)[0]["refreshed"]
    os.utime(out, (t0, t0))
    assert not cli.tick(now=t0 + 14 * 60, jobs=jobs)[0]["refreshed"]
    assert cli.tick(now=t0 + 15 * 60 + 1, jobs=jobs)[0]["refreshed"]


def test_keeper_rule_is_registered_and_enabled():
    from fieldkit.lifecycle import keeper
    assert "roadmap" in keeper.RULES and keeper.load()["rules"]["roadmap"]["enabled"]


def test_a_thousand_commit_repo_is_fast(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    lines = "".join(f"commit refs/heads/main\ncommitter t <t@t> {1600000000 + i} +0000\ndata 2\nc{i % 10}\n\n"
                    for i in range(1000))
    subprocess.run(["git", "fast-import", "--quiet"], cwd=tmp_path, input=lines.encode(), check=True, capture_output=True)
    t = time.time()
    m = core.model(dict(CFG, sources={"git": True}), tmp_path)
    assert len(m["facts"]["commits"]) == core.GIT_LIMIT and time.time() - t < 2


def test_cli_json_and_unknown_job(capsys, toy):
    assert cli.main(["init", str(toy), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["made"]
    assert cli.main(["--json", str(toy)]) == 0
    assert json.loads(capsys.readouterr().out)["stages"]
    assert cli.main(["write", "--job", "no-such-job-xyz"]) == 1


def test_the_page_names_the_jobs_that_run_now_and_the_ones_that_wait(toy, monkeypatch):
    """2026-12-22 (owner): the job being worked on was not on the page. A job counts by its process, not by its word."""
    from fieldkit.lifecycle import tasks, waiting
    book = {"T-1": {"id": "T-1", "title": "[L15-WIN] Rust wave 2", "at": "2026-12-22 01:05:28", "status": "started"},
            "T-2": {"id": "T-2", "title": "dead one", "at": "2026-12-01 01:00:00", "status": "started"},
            "T-3": {"id": "T-3", "title": "finished one", "at": "2026-12-22 01:00:00", "status": "done"}}
    monkeypatch.setattr(tasks, "ledger", lambda: book)
    monkeypatch.setattr(tasks, "is_live", lambda t, now, alive: t["id"] != "T-2")
    monkeypatch.setattr(waiting, "items", lambda: [{"title": "Rust wave 4"}])
    page = core.write(dict(CFG, sources={"git": True, "running": True}), toy, toy / "R.md")
    assert "Working right now: 1" in page and "- Rust wave 2 (since 2026-12-22 01:05)" in page
    assert "waiting for a place: Rust wave 4" in page
    assert "dead one" not in page and "finished one" not in page and "L15" not in page
    assert "Working right now" not in core.write(CFG, toy, toy / "R.md")      # only when the file asks for it


def test_g17_107_a_held_page_that_may_not_be_cut_shorter_leaves_none_of_the_old_page(toy, monkeypatch):
    """Windows refuses the cut while a reader holds the page (a Linux file never does, so the cut is refused here)."""
    import io

    from fieldkit.core import heldfile

    class NoCut(io.FileIO):
        def truncate(self, size=None):
            raise PermissionError(13, "held")

    def held(*a):
        raise PermissionError(5, "Access is denied")
    out = toy / "R.md"
    out.write_text("old page " * 500, encoding="utf-8")
    monkeypatch.setattr(core.os, "replace", held)
    monkeypatch.setattr(heldfile, "open", lambda path, mode: NoCut(path, "r+"), raising=False)
    core.write(CFG, toy, out)
    monkeypatch.undo()
    assert "# ROADMAP: Toy" in out.read_text(encoding="utf-8") and "old page" not in out.read_text(encoding="utf-8")


def test_stages_read_the_master_plan_titles_and_skip_dropped(tmp_path):
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (rows / "E8.md").write_text("---\nstate: OPEN\nplan: the page names each stage\n---\nbody\n")
    (rows / "E9.md").write_text("---\nstate: DROPPED (not needed)\nplan: gone row\n---\nbody\n")
    stages, _ = cli.guess_stages(tmp_path)
    assert [(s["id"], s["title"]) for s in stages] == [("E8", "the page names each stage")]


def test_a_zero_of_working_jobs_says_it_is_one_moment_why_and_what_to_do(toy, monkeypatch):
    """2026-12-28 (owner): "Working right now: 0 / none yet" with no reason sends a reader to have their AI audit the code."""
    from fieldkit.lifecycle import keeper, tasks, waiting
    from fieldkit.method import batch
    monkeypatch.setattr(tasks, "ledger", lambda: {})
    monkeypatch.setattr(waiting, "items", lambda: [])
    monkeypatch.setattr(keeper, "load_state", lambda: {"slot_waits": {
        "A": "done: its pull request waits for the merge", "B": "done: its pull request waits for the merge",
        "C": "blocked, said twice: looked at again once a day", "D": "its last job found nothing left to do", "E": "refused"}})
    journal = [{"kind": "opened", "pr": "7", "members": [1, 2, 3], "at": "2026-12-28 12:37:26"}]
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): journal)
    cfg = dict(CFG, sources={"git": True, "running": True})
    page = core.write(cfg, toy, toy / "R.md")
    assert "Working right now: 0" in page and "none yet" not in page
    assert "one moment in time, not a fault" in page
    assert "GitHub is testing 3 finished changes together since 12:37" in page
    assert page.index("2 rows are finished and wait to be merged") < page.index("1 rows wait for something else first")
    assert "1 rows have nothing a job can do right now" in page and "1 rows are paused" in page
    assert "no search or audit is needed" in page and "fieldkit keeper status" in page
    journal.append({"kind": "merged", "pr": 7})                      # the batch ended: the page no longer says it is tested
    assert "GitHub is testing" not in core.write(cfg, toy, toy / "R.md")
    monkeypatch.setattr(keeper, "load_state", lambda: 1 / 0)         # the reasons cannot be read: still the moment and what to do
    page = core.write(cfg, toy, toy / "R.md")
    assert "one moment in time" in page and "Why no job runs now" not in page and "no search or audit" in page


def test_every_language_explains_the_zero():
    words = core.load_yaml((core.Path(core.__file__).parent / "words.yaml").read_text(encoding="utf-8"))
    for lang in ("en", "es", "it", "pt", "ro"):
        for k in ("idle_moment", "idle_testing", "idle_why_head", "why_merge", "why_first", "why_nothing", "why_other", "idle_do"):
            assert words[lang][k].strip(), (lang, k)
        assert "{at}" in words[lang]["idle_moment"] and "{n}" in words[lang]["idle_testing"] and "fieldkit keeper status" in words[lang]["idle_do"]


def _jobs_with_a_page(tmp_path):
    page = tmp_path / "desk" / "ROADMAP.md"
    page.parent.mkdir()
    page.write_text("# ROADMAP: the real one\n\nThe whole plan: 135 of 221 done\n", encoding="utf-8")
    return {"old": {"out": str(tmp_path / "never-written.md")}, "newest": {"out": str(page), "language": "en"}}, page


def test_g19_504_a_folder_with_no_project_shows_the_newest_job_page_and_names_its_file(tmp_path, capsys, monkeypatch):
    jobs, page = _jobs_with_a_page(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(cli, "load_jobs", lambda: jobs)
    monkeypatch.setattr(cli, "checkout_of", lambda folder: None)      # no checkout: the job page
    monkeypatch.chdir(home)
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert "First step" not in out and "The whole plan: 135 of 221 done" in out
    assert "roadmap of the job newest" in out and str(page) in out and "fk roadmap list" in out
    jobs["later"] = {"out": str(tmp_path / "also-never-written.md")}      # a job with no page yet: the next newest
    assert cli.newest_job_page(home, jobs)[0] == "newest"


def test_g19_504_a_typed_folder_and_a_real_project_are_shown_as_they_are(tmp_path, capsys, monkeypatch):
    jobs, _ = _jobs_with_a_page(tmp_path)
    home, proj = tmp_path / "home", tmp_path / "proj"
    home.mkdir()
    proj.mkdir()
    (proj / "README.md").write_text("- [ ] paint the door\n", encoding="utf-8")
    monkeypatch.setattr(cli, "load_jobs", lambda: jobs)
    monkeypatch.setattr(cli, "first_time", lambda cfg, as_json=False: None)
    assert cli.main([str(home)]) == 0                   # typed: the empty folder's own page, as before
    assert "First step" in capsys.readouterr().out
    monkeypatch.chdir(proj)
    assert cli.main([]) == 0                            # a project of its own: never another job's page
    out = capsys.readouterr().out
    assert "paint the door" in out and "the real one" not in out



def test_g19_504_the_tick_writes_the_master_plan_copy_beside_the_page(toy, tmp_path):
    copy = tmp_path / "MASTER-PLAN.md"
    jobs = {"j": dict(CFG, out=str(toy / "J.md"), repo=str(toy), plan_copy=str(copy))}
    row = cli.tick(now=time.time(), jobs=jobs)[0]
    assert row["refreshed"] and row.get("plan_copy") == str(copy), row
    assert "# Master plan (generated)" in copy.read_text(encoding="utf-8")


def test_g19_504_a_job_without_a_plan_copy_writes_none(toy, tmp_path):
    jobs = {"j": dict(CFG, out=str(toy / "J.md"), repo=str(toy))}
    row = cli.tick(now=time.time(), jobs=jobs)[0]
    assert "plan_copy" not in row and "plan_copy_error" not in row
    assert not (tmp_path / "MASTER-PLAN.md").exists()


def test_g19_512_every_count_line_has_a_line_that_explains_its_zero():
    words = core.load_yaml((core.Path(core.__file__).parent / "words.yaml").read_text(encoding="utf-8"))
    count_lines = ("running", "plan_line")          # lines that can print 0 for a person
    explains = {k for k in words["en"] if k.startswith(("idle_", "why_"))}
    assert {"idle_moment", "idle_do", "why_nothing"} <= explains
    for lang in ("en", "es", "it", "pt", "ro"):
        for k in count_lines:
            assert "{" in words[lang][k], (lang, k)
        assert explains <= set(words[lang]), (lang, sorted(explains - set(words[lang])))
        for k in explains:
            assert words[lang][k].strip(), (lang, k)


def test_g19_512_an_empty_inbox_or_review_says_it_is_one_moment():
    from fieldkit import inbox_index
    for v in (inbox_index.InboxView, inbox_index.ReviewView):
        assert "one moment" in v.empty and "nothing needs doing" in v.empty


def test_g19_506_a_folder_with_no_project_shows_the_checkouts_roadmap_not_a_job_page(tmp_path, monkeypatch):
    home, checkout = tmp_path / "home", tmp_path / "checkout"
    home.mkdir()
    (checkout / "docs" / "plan").mkdir(parents=True)
    monkeypatch.setattr("fieldkit.core.rulesroot.rules_root", lambda code_root=None, **k: checkout)
    assert cli.checkout_of(home) == checkout
    assert cli.checkout_of(checkout) is None            # already there
    typed_project = tmp_path / "proj"
    typed_project.mkdir()
    (typed_project / "README.md").write_text("- [ ] paint the door\n", encoding="utf-8")
    assert cli.checkout_of(typed_project) is None       # a project of its own is never replaced


def test_g19_506_view_in_the_home_folder_reads_the_checkout_never_a_job_page(tmp_path, monkeypatch):
    """The case: a job page exists AND the checkout is found; the view must still go to the checkout."""
    home, checkout = tmp_path / "home", tmp_path / "checkout"
    home.mkdir()
    checkout.mkdir()
    seen = {}

    class Stop(Exception):
        pass

    def project_cfg(folder):
        seen["folder"] = folder
        raise Stop
    monkeypatch.setattr(cli, "checkout_of", lambda folder: checkout)
    monkeypatch.setattr(cli, "newest_job_page", lambda folder, jobs=None: ("job", "file", ["a page"]))
    monkeypatch.setattr(cli, "show_job_page", lambda page, js: seen.setdefault("page", page) and 0)
    monkeypatch.setattr(cli, "project_cfg", project_cfg)
    with pytest.raises(Stop):
        cli.view(home, typed=False)
    assert seen == {"folder": checkout}


def test_the_pages_of_one_keeper_round_read_the_plan_once(monkeypatch, tmp_path):
    """2026-12-30: three pages of one plan read it three times, 16 programs and 11 CPU-seconds each time they were due."""
    from fieldkit.lifecycle import slotfill
    from fieldkit.roadmap import core
    asked = []
    monkeypatch.setattr(core, "rows_at", lambda repo, ref="origin/main": asked.append("rows") or ({"A1": "DONE"}, ref))
    monkeypatch.setattr(core, "plan_summary", lambda repo, ref, rows: asked.append("sum") or {"left": 0})
    slotfill.round_begin()
    try:
        pages = [core.src_plan_rows({}, tmp_path) for _ in range(3)]
    finally:
        slotfill.round_end()
    assert asked == ["rows", "sum"] and pages[0] == pages[2] and pages[0][0]["rows"] == {"A1": "DONE"}
    core.src_plan_rows({}, tmp_path)
    core.src_plan_rows({}, tmp_path)
    assert asked.count("rows") == 3, "outside a round every page reads for itself"
