"""G19.166 (finished rows apart) and G19.167 (a finished plan closes, is kept unchanged and readable, a blank plan starts)."""
import re
import subprocess
import time
from pathlib import Path

import memhelp
import pytest

from fieldkit import masterplan as mp
from fieldkit import planclose as pc
from fieldkit import planrows

REPO = Path(__file__).resolve().parents[1]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=test", "-c",
                           "core.autocrlf=false", *args], check=True, capture_output=True, text=True).stdout


def row(root, ident, state, text="what the row asks for"):
    folder = root / planrows.folder_for(state)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{ident}.md").write_text(planrows.render({"state": state, "plan": f"plain line of {ident}", "text": text}),
                                        encoding="utf-8", newline="\n")


def plan(tmp_path, page=True):
    row(tmp_path, "G1.1", "DONE (PR #1)")
    row(tmp_path, "G1.2", "DROPPED: not needed")
    row(tmp_path, "G1.3", "OPEN")
    row(tmp_path, "G1.4", "OPEN")
    if page:
        pc.write_page(tmp_path, "2026-12-01", [])
    return tmp_path


# -- G19.166 -----------------------------------------------------------------------------------------------------------
def test_a_finished_row_moves_to_done_and_an_open_one_comes_back(tmp_path):
    plan(tmp_path, page=False)
    p, _ = planrows.put("G1.3", state="DONE (PR #9)", root=tmp_path)
    assert p == tmp_path / planrows.DONE_FOLDER / "G1.3.md"
    assert not (tmp_path / planrows.FOLDER / "G1.3.md").exists()
    p, _ = planrows.put("G1.3", state="OPEN: reopened", root=tmp_path)
    assert p == tmp_path / planrows.FOLDER / "G1.3.md" and not (tmp_path / planrows.DONE_FOLDER / "G1.3.md").exists()


def test_counts_and_lookups_read_both_folders(tmp_path):
    plan(tmp_path, page=False)
    assert mp.counts(tmp_path) == {"total": 4, "done": 1, "dropped": 1, "parked": 0, "left": 2, "private": 0}
    assert planrows.path_of("G1.1", tmp_path) == tmp_path / planrows.DONE_FOLDER / "G1.1.md"
    assert set(planrows.load(tmp_path, private=False, done=False)) == {"G1.3", "G1.4"}


def test_tidy_moves_strays_and_keeps_counts(tmp_path):
    plan(tmp_path, page=False)
    (tmp_path / planrows.FOLDER / "G2.1.md").write_text(planrows.render({"state": "DONE (PR #3)", "plan": "x", "text": "t"}),
                                                       encoding="utf-8")
    before = mp.counts(tmp_path)
    assert planrows.misplaced([f"{planrows.FOLDER}/G2.1.md"], tmp_path) == [(f"{planrows.FOLDER}/G2.1.md", planrows.DONE_FOLDER)]
    moved = planrows.tidy(tmp_path)
    assert moved == [(f"{planrows.FOLDER}/G2.1.md", f"{planrows.DONE_FOLDER}/G2.1.md")]
    assert mp.counts(tmp_path) == before and planrows.tidy(tmp_path) == []


def test_place_gate_refuses_a_finished_row_in_the_open_folder(tmp_path):
    plan(tmp_path, page=False)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert planrows.place_gate(tmp_path) is None
    p = tmp_path / planrows.FOLDER / "G1.3.md"
    p.write_text(p.read_text(encoding="utf-8").replace("state: OPEN", "state: DONE (PR #4)"), encoding="utf-8")
    git(tmp_path, "commit", "-qam", "finish by hand")
    found = planrows.place_gate(tmp_path)
    assert found and "G1.3.md belongs in docs/plan/done" in found and "--tidy" in found


def test_an_older_pull_request_follows_the_move(tmp_path):
    """Done when 2: an edit made before the move lands in docs/plan/done by git's rename detection; nothing conflicts."""
    row(tmp_path, "G1.1", "OPEN", text="line one\nline two\nline three\nline four\nline five")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "old")
    p = tmp_path / planrows.FOLDER / "G1.1.md"
    p.write_text(p.read_text(encoding="utf-8") + "- a note from an older pull request\n", encoding="utf-8", newline="\n")
    git(tmp_path, "commit", "-qam", "old note")
    git(tmp_path, "switch", "-q", "main")
    planrows.put("G1.1", state="DONE (PR #5)", root=tmp_path)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "move")
    git(tmp_path, "merge", "-q", "--no-edit", "old")
    done = (tmp_path / planrows.DONE_FOLDER / "G1.1.md").read_text(encoding="utf-8")
    assert "older pull request" in done and "DONE (PR #5)" in done
    assert not (tmp_path / planrows.FOLDER / "G1.1.md").exists()


def test_the_readme_says_where_rows_are_for_a_person_alone():
    text = (REPO / "docs" / "plan" / "README.md").read_text(encoding="utf-8")
    for words in ("docs/plan/rows", "docs/plan/done", "docs/plan/closed", "fieldkit plan master left"):
        assert words in text


# -- G19.167: the close ------------------------------------------------------------------------------------------------
def test_the_review_shows_each_unfinished_row(tmp_path):
    plan(tmp_path)
    blocks = pc.review_lines(tmp_path, pc.unfinished(tmp_path))
    assert list(blocks) == ["G1.3", "G1.4"]
    assert blocks["G1.3"][0].startswith("G1.3: plain line of G1.3")
    assert "written" in blocks["G1.3"][1] and "proof:" in blocks["G1.3"][2]


def test_no_row_is_carried_without_an_answer(tmp_path):
    plan(tmp_path)
    with pytest.raises(pc.CloseError, match="G1.4"):
        pc.close(tmp_path, {"G1.3": "carry"}, "test")
    assert not (tmp_path / pc.CLOSED).exists()


def test_answers_file_words():
    assert pc.read_answers("G1.3: carry\nG1.4: f  # done in PR 7\n\nG1.5: d") == {"G1.3": "carry", "G1.4": "finished",
                                                                                    "G1.5": "dropped"}
    with pytest.raises(pc.CloseError):
        pc.read_answers("G1.3: maybe")


def test_one_key_carries_all():
    blocks = {"G1.3": ["G1.3: x"], "G1.4": ["G1.4: y"], "G1.5": ["G1.5: z"]}
    said = iter(["f", "A"])
    assert pc.ask_each(blocks, ask=lambda _p: next(said), say=lambda *_: None) == {
        "G1.3": "finished", "G1.4": "carry", "G1.5": "carry"}


def test_close_keeps_the_plan_and_starts_a_blank_one(tmp_path):
    plan(tmp_path)
    r = pc.close(tmp_path, {"G1.3": "carry", "G1.4": "dropped"}, "answers file a.txt", end="2026-12-26")
    folder = tmp_path / pc.CLOSED / "2026-12-01--2026-12-26"
    assert r["name"] == folder.name and (r["done"], r["dropped"], r["carried"]) == (1, 2, 1)
    assert sorted(p.name for p in (folder / "rows").iterdir()) == ["G1.1.md", "G1.2.md", "G1.3.md", "G1.4.md"]
    sums = (folder / pc.SUMS).read_text(encoding="utf-8").splitlines()
    assert len(sums) == 6 and all(re.match(r"^[0-9a-f]{64}  \S+$", s) for s in sums)
    page = (folder / pc.PAGE).read_text(encoding="utf-8")
    assert "start: 2026-12-01" in page and "end: 2026-12-26" in page and "carried: 1" in page
    assert "| G1.3 | carried | answers file a.txt |" in page and "| G1.1 | done | finished inside the plan |" in page
    assert sorted(p.name for p in (tmp_path / planrows.FOLDER).iterdir()) == ["G1.3.md"]    # the carried row keeps its name
    assert not any((tmp_path / planrows.DONE_FOLDER).iterdir())
    got = pc.page(tmp_path)
    assert got["started"] == "2026-12-26" and got["closed"][0]["sha"] == r["sha"]
    assert pc.verify(tmp_path)[0] == 0


@pytest.mark.parametrize("harm", ["edit", "add", "remove", "sums"])
def test_verify_names_a_changed_closed_plan(tmp_path, harm):
    plan(tmp_path)
    pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    folder = tmp_path / pc.CLOSED / "2026-12-01--2026-12-26"
    target = folder / "rows" / "G1.1.md"
    if harm == "edit":
        target.write_text(target.read_text(encoding="utf-8") + "x\n", encoding="utf-8")
    elif harm == "add":
        (folder / "rows" / "G9.9.md").write_text("new", encoding="utf-8")
    elif harm == "remove":
        target.unlink()
    else:
        (folder / pc.SUMS).write_text("0" * 64 + "  PLAN.md\n", encoding="utf-8")
    rc, lines = pc.verify(tmp_path)
    assert rc == 3 and "CHANGED" in lines[0]
    assert {"edit": "G1.1.md: changed", "add": "G9.9.md: added", "remove": "G1.1.md: removed", "sums": "SHA256SUMS"}[harm] in "\n".join(lines)


def test_the_push_gate_refuses_a_change_to_a_closed_plan(tmp_path):
    plan(tmp_path)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "close")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD~1")
    assert pc.closed_gate(tmp_path) is None                  # the close itself: a new, whole folder
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    p = tmp_path / pc.CLOSED / "2026-12-01--2026-12-26" / "rows" / "G1.2.md"
    p.write_text("rewritten history\n", encoding="utf-8")
    git(tmp_path, "commit", "-qam", "edit the past")
    found = pc.closed_gate(tmp_path)
    assert found and "G1.2.md belongs to a closed plan" in found


def test_the_last_row_finished_closes_the_plan_in_the_same_step(tmp_path):
    plan(tmp_path)
    planrows.put("G1.3", state="DONE (PR #6)", root=tmp_path)
    assert not (tmp_path / pc.CLOSED).exists()
    planrows.put("G1.4", state="DONE (PR #7)", root=tmp_path)
    assert len(pc.page(tmp_path)["closed"]) == 1 and pc.verify(tmp_path)[0] == 0


def test_no_close_without_the_page_of_the_open_plan(tmp_path):
    plan(tmp_path, page=False)
    planrows.put("G1.3", state="DONE", root=tmp_path)
    planrows.put("G1.4", state="DONE", root=tmp_path)
    assert not (tmp_path / pc.CLOSED).exists()


def test_left_shows_the_open_plan_first_and_lifetime_from_stored_counts(tmp_path, monkeypatch):
    plan(tmp_path)
    pc.write_page(tmp_path, "2026-12-26", [{"name": "2026-11-01--2026-12-01", "sha": "a" * 64, "rows": 900, "done": 850,
                                            "dropped": 30, "carried": 20}])
    monkeypatch.setenv("FIELDKIT_SCREEN_LANG", "en")
    line = mp.left_line(tmp_path)
    assert line.index("2 left") < line.index("earlier plans: 1 closed (850 done")     # no closed folder exists at all


def test_the_line_every_hook_and_brief_carries_names_only_the_open_plan(tmp_path, monkeypatch):
    from fieldkit import plan as carried
    plan(tmp_path)
    pc.write_page(tmp_path, "2026-12-26", [{"name": "2026-11-01--2026-12-01", "sha": "a" * 64, "rows": 900, "done": 850,
                                            "dropped": 30, "carried": 20}])
    monkeypatch.setenv("FIELDKIT_SCREEN_LANG", "en")
    line = carried.next_(tmp_path)["line"]
    assert "2 left" in line and "earlier plans" not in line        # 49 characters too many broke a hand-over's size cap
    assert "earlier plans: 1 closed" in mp.left_line(tmp_path)     # the command that is asked still says them


def test_a_row_of_a_closed_plan_is_found_and_listed(tmp_path, capsys):
    plan(tmp_path)
    pc.close(tmp_path, {"G1.3": "finished", "G1.4": "finished"}, "t", end="2026-12-26")
    assert pc.find("G1.2", tmp_path)[0] == "2026-12-01--2026-12-26"
    assert pc.listing(tmp_path)[0].startswith("2026-12-01--2026-12-26: 4 rows, 3 done, 1 dropped, 0 carried")
    a = type("A", (), {"repo": str(tmp_path), "state": None, "text": None})()
    assert planrows.cli("row", "G1.2", a) == 0
    assert "closed plan 2026-12-01--2026-12-26" in capsys.readouterr().out


def test_close_of_5000_rows_time_and_peak_memory(tmp_path):
    """Done when 12. Measured on the L15 (2026-12-26): see docs/plan/rows/G19.167.md for the numbers."""
    for n in range(5000):
        row(tmp_path, f"Q{n // 100}.{n % 100}", "DONE (PR #1)" if n % 10 else "OPEN")
    pc.write_page(tmp_path, "2026-01-01", [])
    answers = {i: "carry" for i in pc.unfinished(tmp_path)}
    got = {}

    def run():
        t = time.perf_counter()
        got["r"] = pc.close(tmp_path, answers, "t", end="2026-12-26")
        got["s"] = time.perf_counter() - t

    peak = memhelp.peak(run, 80 * 2**20) / 2**20
    r, seconds = got["r"], got["s"]
    print(f"close of 5000 rows: {seconds:.2f} s, peak {peak:.1f} MB")
    assert r["rows"] == 5000 and r["carried"] == 500
    assert peak < 80                                          # the loop budget (loop.a-history-is-read-in-portions)
    assert pc.verify(tmp_path)[0] == 0


def test_a_lesson_kept_in_a_moved_row_is_still_found(tmp_path):
    from fieldkit import memory_trace
    plan(tmp_path)
    trace = {"lesson": {"where": "docs/plan/rows/G1.1.md", "token": "what the row asks", "how": "plan row"}}
    assert memory_trace.problems(tmp_path, trace) == []                 # the row lies in docs/plan/done
    pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    assert memory_trace.problems(tmp_path, trace) == []                 # and then in the closed plan
    assert memory_trace.problems(tmp_path, {"x": {"where": "docs/plan/rows/G9.9.md", "token": "t"}}) == [
        "x: docs/plan/rows/G9.9.md is gone"]


def test_a_named_row_changed_in_done_counts_as_changed():
    subjects = ["G1.1: finish it"]
    assert planrows.named_unchanged(subjects, {f"{planrows.DONE_FOLDER}/G1.1.md"}, lambda r: True) == []
    assert planrows.named_unchanged(subjects, set(), lambda r: True) == [("G1.1", "G1.1: finish it")]


# -- the five mistakes of the review of PR 3362 ------------------------------------------------------------------------
TABLE = """# Old plan

| Row | What | State |
|---|---|---|
| G1.1 | the table still says open | OPEN |
| G5.1 | finished work kept only in the table | DONE (PR #2) |
| G5.2 | open work kept only in the table | OPEN |
"""


def test_a_closed_plan_never_reopens_its_table_rows(tmp_path, capsys):
    """Mistake 1: after the close the old table lines count nowhere, every finished row is in the closed plan,
    and `fk row` prints the closed state, never the table's OPEN."""
    plan(tmp_path)
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text(TABLE, encoding="utf-8")
    assert set(pc.unfinished(tmp_path)) == {"G1.3", "G1.4", "G5.2"}          # the table-only open row is reviewed
    r = pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry", "G5.2": "carry"}, "t", end="2026-12-26")
    assert (r["done"], r["dropped"], r["carried"]) == (2, 1, 3)               # G1.1 and G5.1 done, G1.2 dropped
    assert mp.counts(tmp_path)["left"] == 3 == r["carried"]
    assert pc.lifetime(tmp_path)["done"] == 2
    folder = tmp_path / pc.CLOSED / r["name"]
    assert (folder / "rows" / "G5.1.md").is_file() and (folder / "tables" / "HARNESS-PLAN.md").is_file()
    assert (tmp_path / planrows.FOLDER / "G5.2.md").is_file()                 # carried: its own file now
    a = type("A", (), {"repo": str(tmp_path), "state": None, "text": None})()
    for ident in ("G1.1", "G5.1"):
        assert planrows.cli("row", ident, a) == 0
        out = capsys.readouterr().out
        assert "closed plan" in out and "OPEN" not in out
    assert pc.verify(tmp_path)[0] == 0


def test_an_interrupted_close_goes_on_into_one_folder(tmp_path, monkeypatch):
    """Mistake 2: a move that fails, then the close again: one folder, every row, verify 0."""
    plan(tmp_path)
    real, failed = Path.unlink, []

    def unlink(self, missing_ok=False):
        if self.name == "G1.2.md" and not failed:
            failed.append(self)
            raise PermissionError("held by another program")
        return real(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", unlink)
    with pytest.raises(pc.CloseError, match="goes on"):
        pc.close(tmp_path, {"G1.3": "carry", "G1.4": "finished"}, "t", end="2026-12-26")
    assert pc.verify(tmp_path)[0] == 3                                        # the record is not whole yet
    r = pc.close(tmp_path, {}, "t", end="2026-12-26")                         # the answers are in its PLAN.md
    folders = [d.name for d in (tmp_path / pc.CLOSED).iterdir()]
    assert folders == ["2026-12-01--2026-12-26"] == [r["name"]]
    assert sorted(p.name for p in (tmp_path / pc.CLOSED / r["name"] / "rows").iterdir()) == [
        "G1.1.md", "G1.2.md", "G1.3.md", "G1.4.md"]
    assert (r["done"], r["dropped"], r["carried"]) == (2, 1, 1)
    assert pc.verify(tmp_path)[0] == 0 and len(pc.page(tmp_path)["closed"]) == 1


def test_a_build_cut_short_leaves_the_open_plan_whole(tmp_path, monkeypatch):
    """Mistake 2: a close that dies while it builds changes no row; the next close makes one folder."""
    plan(tmp_path)
    real = pc.write_sums

    def broken(folder):
        raise OSError("disk full")
    monkeypatch.setattr(pc, "write_sums", broken)
    with pytest.raises(OSError):
        pc.close(tmp_path, {"G1.3": "carry", "G1.4": "dropped"}, "t", end="2026-12-26")
    assert mp.counts(tmp_path)["left"] == 2 and not pc._plans(tmp_path)
    monkeypatch.setattr(pc, "write_sums", real)
    monkeypatch.setattr(pc.os, "getpid", lambda: 999999)                      # the next run is another program
    r = pc.close(tmp_path, {"G1.3": "carry", "G1.4": "dropped"}, "t", end="2026-12-26")
    assert [d.name for d in pc._plans(tmp_path)] == [r["name"]] and pc.verify(tmp_path)[0] == 0


def test_two_files_of_one_row_are_refused_before_any_change(tmp_path):
    """Mistake 3: the same id in docs/plan/done and docs/plan/rows: both are named, nothing moves."""
    plan(tmp_path)
    stray = tmp_path / planrows.FOLDER / "G1.1.md"
    stray.write_text(planrows.render({"state": "OPEN", "plan": "p", "text": "a stray copy"}), encoding="utf-8")
    with pytest.raises(pc.CloseError, match="two files hold row G1.1") as e:
        pc.close(tmp_path, {"G1.1": "carry", "G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    assert "done" in str(e.value) and "rows" in str(e.value)
    assert stray.is_file() and (tmp_path / planrows.DONE_FOLDER / "G1.1.md").is_file()
    assert not (tmp_path / pc.CLOSED).exists()


def test_an_unreadable_row_is_refused_before_any_change(tmp_path):
    """Mistake 4: a row file with no header is never carried without the review."""
    plan(tmp_path)
    (tmp_path / planrows.FOLDER / "G1.9.md").write_text("no header at all\n", encoding="utf-8")
    with pytest.raises(pc.CloseError, match="G1.9.md cannot be read"):
        pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    assert not (tmp_path / pc.CLOSED).exists()


@pytest.mark.parametrize("verb", ["rev-parse", "ls-tree", "diff", "show"])
def test_the_gate_says_not_checked_when_git_fails(tmp_path, monkeypatch, verb):
    """Mistake 5: each git read the gate makes fails once: NOT CHECKED, never a pass."""
    plan(tmp_path)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "close")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert pc.closed_gate(tmp_path) is None
    real = pc._git
    monkeypatch.setattr(pc, "_git", lambda root, *a: (128, "fatal: broken") if a[0] == verb else real(root, *a))
    found = pc.closed_gate(tmp_path)
    assert found and "NOT CHECKED" in found


def test_the_review_says_not_checked_when_git_log_fails(tmp_path, monkeypatch):
    """Mistake 5: a failed git log is never 'no commit names it'."""
    plan(tmp_path)
    monkeypatch.setattr(pc, "_git", lambda root, *a: (128, "fatal: broken"))
    blocks = pc.review_lines(tmp_path, pc.unfinished(tmp_path))
    assert "NOT CHECKED" in blocks["G1.3"][1] and "NOT CHECKED" in blocks["G1.3"][2]
    assert "no commit names it" not in "\n".join(blocks["G1.3"])


def test_the_roadmap_drops_the_tables_of_a_closed_plan_only():
    """Mistake 1 at origin/main: the roadmap reads the same blobs; row files stay, table lines go after a close."""
    blobs = {"docs/HARNESS-PLAN.md": TABLE, "docs/plan/done/G1.1.md": "x"}
    assert set(pc.open_tables(blobs)) == {"docs/HARNESS-PLAN.md"}
    blobs[pc.OPEN_PAGE] = f"closed: 2026-12-01--2026-12-26 sha256={'a' * 64} rows=1 done=1 dropped=0 carried=0\n"
    assert pc.open_tables(blobs) == {}


# -- the second review of PR 3362 (A to E) -----------------------------------------------------------------------------
def test_after_a_close_the_old_tables_clash_with_nothing(tmp_path):
    """A: one id with two texts in the two tables, hidden by a state-only row file: after the close `check` is 0 and
    a new row never takes a closed row's number."""
    plan(tmp_path)
    docs = tmp_path / "docs"
    (docs / "HARNESS-PLAN.md").write_text("| Row | What | State |\n|---|---|---|\n| C1 | one text | DONE |\n", encoding="utf-8")
    (docs / "P53-ACTION-PLAN.md").write_text("| Row | What | State |\n|---|---|---|\n| C1 | quite another thing | DONE |\n",
                                             encoding="utf-8")
    (tmp_path / planrows.DONE_FOLDER / "C1.md").write_text(planrows.render({"state": "DONE", "plan": "p", "text": ""}),
                                                          encoding="utf-8")
    row(tmp_path, "X1", "DONE (PR #4)")
    pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    assert mp.id_clashes(tmp_path) == {}
    assert mp.free_id(tmp_path) == "X2"                                       # X1 lives only in the closed plan


def test_fk_plan_progress_does_not_reopen_the_tables_of_a_closed_plan(tmp_path):
    """B: a table line OPEN whose file says DONE, committed, closed, committed: the newest sample's open rows are the
    carried rows and the finished rows still count."""
    from fieldkit import plan_progress as pp
    plan(tmp_path)
    (tmp_path / "docs" / "P53-ACTION-PLAN.md").write_text(
        "| Row | What | State |\n|---|---|---|\n| G1.1 | the table says open | OPEN |\n| G5.1 | table only | DONE |\n",
        encoding="utf-8")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "close")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    samples = pp.history(tmp_path)
    before, after = pp.counts(samples[0][2], samples[0][2]), pp.counts(samples[-1][2], samples[0][2])
    assert before["open"] == 2 and after["open"] == 2
    assert after["done"] == before["done"] == 2 and after["dropped"] == 1


def test_a_carried_state_only_row_keeps_the_words_of_its_table(tmp_path):
    """C: the row file holds only a state; its words are in the table. After the close both files have them."""
    plan(tmp_path)
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text(
        "| Row | What | State |\n|---|---|---|\n| P38 | the words of P38 | OPEN |\n| P39 | the words of P39 | OPEN |\n",
        encoding="utf-8")
    for i, state in (("P38", "OPEN"), ("P39", "DONE")):
        (tmp_path / planrows.folder_for(state) / f"{i}.md").write_text(
            planrows.render({"state": state, "plan": "docs/HARNESS-PLAN.md", "text": ""}), encoding="utf-8")
    r = pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry", "P38": "carry"}, "t", end="2026-12-26")
    folder = tmp_path / pc.CLOSED / r["name"] / "rows"
    for p in (tmp_path / planrows.FOLDER / "P38.md", folder / "P38.md", folder / "P39.md"):
        assert "the words of P" in planrows.parse(p.read_text(encoding="utf-8"))["text"]
    assert mp.entries(tmp_path)["P38"]["text"] == "the words of P38"
    assert planrows.parse((tmp_path / planrows.FOLDER / "P38.md").read_text(encoding="utf-8"))["state"] == "OPEN"


@pytest.mark.parametrize("between", ["finished", "reopened"])
def test_resuming_a_close_keeps_what_changed_in_between(tmp_path, monkeypatch, between):
    """D: the close stops before its line in OPEN.md; a row is finished (or reopened) the normal way; the close goes on
    and leaves that row exactly as it is now."""
    plan(tmp_path)
    real = pc.write_page

    def broken(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(pc, "write_page", broken)
    with pytest.raises(OSError):
        pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    monkeypatch.setattr(pc, "write_page", real)
    if between == "finished":
        planrows.put("G1.3", state="DONE: merged PR 9", root=tmp_path)
        want = (planrows.DONE_FOLDER, "DONE: merged PR 9")
    else:
        planrows.put("G1.1", state="OPEN: reopened", root=tmp_path)
        want = (planrows.FOLDER, "OPEN: reopened")
    ident = "G1.3" if between == "finished" else "G1.1"
    r = pc.close(tmp_path, {}, "t", end="2026-12-26")
    p = tmp_path / want[0] / f"{ident}.md"
    assert planrows.parse(p.read_text(encoding="utf-8"))["state"] == want[1]
    assert r["kept"] == [f"{want[0]}/{ident}.md"]


def test_an_old_open_alias_is_not_carried_as_work(tmp_path):
    """E: G1.1 DONE with alias P7, a table line P7 OPEN: 0 left before, 0 left after, P7 kept as a file."""
    plan(tmp_path)
    (tmp_path / planrows.DONE_FOLDER / "G1.1.md").write_text(
        planrows.render({"state": "DONE", "plan": "p", "text": "t", "alias": "P7"}), encoding="utf-8")
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text("| Row | What | State |\n|---|---|---|\n| P7 | old | OPEN |\n",
                                                      encoding="utf-8")
    left = mp.counts(tmp_path)["left"]
    r = pc.close(tmp_path, {"G1.3": "finished", "G1.4": "finished"}, "t", end="2026-12-26")
    assert left == 2 and mp.counts(tmp_path)["left"] == 0 and r["carried"] == 0
    assert (tmp_path / pc.CLOSED / r["name"] / "rows" / "P7.md").is_file()


def test_a_failed_build_can_be_tried_again_in_the_same_process(tmp_path, monkeypatch):
    """E: no fake PID: the second try in the same process builds in a fresh folder."""
    plan(tmp_path)
    real = pc.write_sums

    def broken(folder):
        raise OSError("disk full")
    monkeypatch.setattr(pc, "write_sums", broken)
    with pytest.raises(OSError):
        pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    monkeypatch.setattr(pc, "write_sums", real)
    r = pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    assert [d.name for d in pc._plans(tmp_path)] == [r["name"]] and pc.verify(tmp_path)[0] == 0


def test_the_commit_guard_never_takes_a_closed_table_row_as_open(tmp_path, monkeypatch):
    """Third review, 1: P22 is DONE in its row file and PLANNED in the old table. The close moves the row file away; a
    brief that names P22 still opens no guard file, a carried row still does, and the inbox still knows P22."""
    import json
    from fieldkit import plan as harness_plan
    from fieldkit.autopilot import hardlines, inbox
    plan(tmp_path)
    row(tmp_path, "P22", "DONE (PR #22)")
    row(tmp_path, "P24", "OPEN")
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text(
        "| Row | What | State |\n|---|---|---|\n| P22 | finished | PLANNED |\n| P23 | only in the table | PLANNED |\n"
        "| P24 | has a row file | PLANNED |\n", encoding="utf-8")
    monkeypatch.setattr(harness_plan, "ROOT", tmp_path)

    def item(ident):
        t = tmp_path / f"{ident}.jsonl"
        t.write_text(json.dumps({"type": "user", "message": {"content": f"Work on plan item {ident}."}}) + "\n",
                     encoding="utf-8")
        return hardlines.plan_item(str(t))

    def check():
        assert [item(i) for i in ("P22", "P23", "P24")] == [None, "P23", "P24"]
        for problem in (inbox.plan_row_problem, inbox.command_problem):
            assert problem("fieldkit plan row P22", tmp_path) == ""
            assert "P99" in problem("fieldkit plan row P99", tmp_path)
    check()
    pc.close(tmp_path, {i: "carry" for i in pc.unfinished(tmp_path)}, "t", end="2026-12-26")
    assert not (tmp_path / planrows.DONE_FOLDER / "P22.md").exists()
    check()


def test_a_new_idea_never_takes_the_number_of_a_finished_row(tmp_path, monkeypatch):
    """Third review, 2: with an empty idea store the next number is above docs/plan/done and above a closed plan."""
    from fieldkit import ideas
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "owner_terminal", lambda: True)
    plan(tmp_path)
    row(tmp_path, "P5", "OPEN")
    row(tmp_path, "P9", "DONE (PR #9)", text="the finished words")
    done = tmp_path / planrows.DONE_FOLDER / "P9.md"
    before = done.read_bytes()
    assert ideas._next_plan_id({"ideas": []}, tmp_path) == "P10"
    ideas.add("A new idea", "it helps", root=tmp_path)
    assert ideas.set_status(["I-01"], "accepted", tmp_path)[0]["plan_id"] == "P10"
    assert done.read_bytes() == before and not (tmp_path / planrows.FOLDER / "P9.md").exists()
    (tmp_path / planrows.FOLDER / "P10.md").unlink()             # P9 is the highest number again
    r = pc.close(tmp_path, {i: "carry" for i in pc.unfinished(tmp_path)}, "t", end="2026-12-26")
    assert (tmp_path / pc.CLOSED / r["name"] / "rows" / "P9.md").read_bytes() == before
    assert ideas._next_plan_id({"ideas": []}, tmp_path) == "P10"


def test_a_close_repoints_a_note_that_names_a_moved_row_and_gates_run(tmp_path, capsys, monkeypatch):
    plan(tmp_path)
    proof = tmp_path / "proofs.yaml"
    proof.write_text("- row: docs/plan/done/G1.1.md\n- row: docs/plan/rows/G1.3.md\n- row: docs/plan/rows/G1.4.md\n",
                     encoding="utf-8", newline="\n")
    assert "docs/plan/done/G1.1.md" in proof.read_text(encoding="utf-8")         # the case is there
    monkeypatch.setattr(pc, "_gates", lambda root: "")
    r = pc.close(tmp_path, {"G1.3": "carry", "G1.4": "dropped"}, "a", end="2026-12-26")
    base = "docs/plan/closed/2026-12-01--2026-12-26/rows/"
    assert r["repointed"] == ["proofs.yaml"]
    assert proof.read_text(encoding="utf-8") == (
        f"- row: {base}G1.1.md\n- row: docs/plan/rows/G1.3.md\n- row: {base}G1.4.md\n")   # carried row stays
    monkeypatch.setattr(pc, "_gates", lambda root: "gate x refused")
    assert pc._said({**r, "root": tmp_path}, print) == 3
    assert "NOT CLOSED CLEAN" in capsys.readouterr().out


def test_a_line_added_to_an_old_table_after_the_close_is_never_an_open_row(tmp_path):
    """B again: the old tables are history. A state line a person adds to one after the close counts for nothing."""
    from fieldkit import plan_progress as pp
    plan(tmp_path)
    table = tmp_path / "docs" / "P53-ACTION-PLAN.md"
    table.write_text("| Row | What | State |\n|---|---|---|\n| G5.1 | table only | DONE |\n", encoding="utf-8")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    pc.close(tmp_path, {"G1.3": "carry", "G1.4": "carry"}, "t", end="2026-12-26")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "close")
    table.write_text(table.read_text(encoding="utf-8") + "| G7.7 | a line added later | OPEN |\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "a late line")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    samples = pp.history(tmp_path)
    assert len(samples) >= 3 and samples[-1][1] != samples[-2][1]            # the late commit is a sample of its own
    assert "G5.1" in samples[-1][2] and "G7.7" not in samples[-1][2]


def test_g19_458_mark_gate_names_a_row_with_no_row_file_change(tmp_path):
    plan(tmp_path, page=False)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    (tmp_path / "x.txt").write_text("x", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "G1.3 does the work")
    found = planrows.mark_gate(tmp_path)
    assert found and found.startswith("NOTE: G1.3 ")
    p = tmp_path / planrows.FOLDER / "G1.3.md"
    p.write_text(p.read_text(encoding="utf-8") + "- part merged\n", encoding="utf-8")
    git(tmp_path, "commit", "-qam", "mark the row")
    assert planrows.mark_gate(tmp_path) is None
