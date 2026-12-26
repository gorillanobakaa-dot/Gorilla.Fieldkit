"""G19.166 (finished rows live in docs/plan/done) and G19.169 (a plan closes, is kept unchanged, a blank plan starts)."""
import ast
import subprocess
import time
import tracemalloc
from pathlib import Path

import pytest

from fieldkit import masterplan, planclose, planrows

ROOT = Path(__file__).resolve().parents[1]


def row(root, ident, state, folder=planrows.OPEN, plan="a plain line"):
    p = Path(root) / folder / f"{ident}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\nstate: {state}\nplan: {plan}\n---\nThe text of {ident}.\n", encoding="utf-8", newline="\n")
    return p


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=test",
                           "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True).stdout


# -- G19.166 -----------------------------------------------------------------------------------------------------------
def test_a_finished_row_moves_to_done_and_back_when_it_opens_again(tmp_path):
    row(tmp_path, "G1.1", "OPEN")
    p, _ = planrows.put("G1.1", state="DONE: PR 1", root=tmp_path)
    assert p == tmp_path / planrows.DONE / "G1.1.md" and not (tmp_path / planrows.OPEN / "G1.1.md").exists()
    p, _ = planrows.put("G1.1", state="OPEN: again", root=tmp_path)
    assert p == tmp_path / planrows.OPEN / "G1.1.md" and not (tmp_path / planrows.DONE / "G1.1.md").exists()
    planrows.put("G1.2", text="dropped", state="DROPPED: twice", root=tmp_path)
    assert (tmp_path / planrows.DONE / "G1.2.md").is_file()


def test_counts_read_both_folders_and_a_finished_row_is_found(tmp_path):
    row(tmp_path, "G1.1", "OPEN")
    row(tmp_path, "G1.2", "DONE: x", planrows.DONE)
    row(tmp_path, "G1.3", "DROPPED: y", planrows.DONE)
    c = masterplan.counts(tmp_path)
    assert (c["left"], c["done"], c["dropped"]) == (1, 1, 1)
    assert planrows.path_of("G1.2", tmp_path) == tmp_path / planrows.DONE / "G1.2.md"
    assert set(planrows.load(tmp_path, private=False, which="open")) == {"G1.1"}


def test_a_row_in_rows_that_says_finished_is_found(tmp_path):
    row(tmp_path, "G1.1", "OPEN")
    row(tmp_path, "G1.2", '"DONE: quoted"')
    assert [p for p, _ in planrows.stray(tmp_path)] == [f"{planrows.OPEN}/G1.2.md"]
    assert planrows.stray(tmp_path, [f"{planrows.OPEN}/G1.1.md"]) == []
    assert planclose.tidy(tmp_path) == ["G1.2"] and (tmp_path / planrows.DONE / "G1.2.md").is_file()


def _strings(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr) and n.values and isinstance(n.values[0], ast.Constant):
        return n.values[0].value
    return None


def folder_readers(base):
    """-> [(file, line)] of code that builds a path to docs/plan/rows."""
    out = []
    for p in sorted(Path(base).rglob("*.py")):
        if p.name == "planrows.py":
            continue
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            s = _strings(n)
            hit = s is not None and s.startswith("docs/plan/rows")
            hit = hit or (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div) and getattr(n.right, "value", None) == "rows"
                          and isinstance(n.left, ast.BinOp) and getattr(n.left.right, "value", None) == "plan")
            if hit:
                out.append((p, n.lineno))
    return out


NAMES = ("plan/done", "planrows.OPEN", "planrows.DONE", "planrows.WHERE", '"done"')


def test_every_reader_of_the_plan_folder_names_which_folder_it_needs():
    found = folder_readers(ROOT / "fieldkit")
    assert found, "the scan finds nothing: it is broken"
    bad = []
    for p, n in found:
        line = p.read_text(encoding="utf-8").splitlines()[n - 1]
        if not any(w in line for w in NAMES):
            bad.append(f"{p.relative_to(ROOT).as_posix()}:{n}: {line.strip()}")
    assert not bad, "name planrows.OPEN or planrows.DONE on the line:\n" + "\n".join(bad)


def test_the_plan_readme_says_where_rows_are_in_five_lines():
    text = (ROOT / "docs" / "plan" / "README.md").read_text(encoding="utf-8")
    for words in ("docs/plan/rows", "docs/plan/done", "docs/plan/closed", "fieldkit plan master left"):
        assert words in text


# -- an older open change cannot turn main red (job point 2) ------------------------------------------------------------
def test_an_older_branch_lands_on_moved_rows_without_a_conflict_and_a_stray_is_tidied(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    row(tmp_path, "G1.1", "DONE: PR 1")
    row(tmp_path, "G1.2", "OPEN")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "old")
    row(tmp_path, "G1.1", "DONE: PR 1, and the evidence")       # edits a row main is about to move
    row(tmp_path, "G1.3", "DONE: an old branch adds a finished row in rows")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "old branch")
    git(tmp_path, "checkout", "-q", "main")
    assert planclose.tidy(tmp_path) == ["G1.1"]
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "move finished rows")
    git(tmp_path, "merge", "-q", "--no-edit", "old")             # raises on a conflict
    assert "and the evidence" in (tmp_path / planrows.DONE / "G1.1.md").read_text(encoding="utf-8")
    assert not (tmp_path / planrows.OPEN / "G1.1.md").exists()
    assert planclose.tidy(tmp_path) == ["G1.3"]                  # the next put or keeper flip moves it


# -- G19.169: the close --------------------------------------------------------------------------------------------------
def plan_of(tmp_path):
    row(tmp_path, "G1.1", "DONE: PR 1", planrows.DONE)
    row(tmp_path, "G1.2", "DROPPED: twice", planrows.DONE)
    row(tmp_path, "G1.3", "OPEN", plan="carry me")
    row(tmp_path, "G1.4", "OPEN", plan="finish me")
    row(tmp_path, "G1.5", "PARKED: later", plan="drop me")
    planclose.write_open_page(tmp_path, "2026-12-01", [])


def test_the_close_moves_the_plan_into_its_folder_with_sums_and_a_page(tmp_path):
    plan_of(tmp_path)
    answers = tmp_path / "answers.txt"
    answers.write_text("G1.3: carry\nG1.4: finished\nG1.5 dropped  # set aside\n", encoding="utf-8")
    rows = planclose.unfinished(tmp_path)
    got, missing = planclose.settle(rows, planclose.read_answers(answers))
    assert not missing
    dest = planclose.close(tmp_path, got, "answers file", today="2026-12-26")
    assert dest.name == "2026-12-01_2026-12-26"
    assert sorted(p.name for p in (dest / "rows").iterdir()) == ["G1.1.md", "G1.2.md", "G1.3.md", "G1.4.md", "G1.5.md"]
    assert [p.name for p in (tmp_path / planrows.OPEN).iterdir()] == ["G1.3.md"]     # carried, same name
    assert not list((tmp_path / planrows.DONE).iterdir())
    h = planclose.head(dest / planclose.PAGE)
    assert (h["start"], h["end"], h["done"], h["dropped"], h["carried"], h["rows"]) == \
        ("2026-12-01", "2026-12-26", "2", "2", "1", "5")
    page = (dest / planclose.PAGE).read_text(encoding="utf-8")
    assert "| G1.3 | carried to the open plan, same name | answers file |" in page
    assert planclose.head(dest / "rows" / "G1.4.md")["state"].startswith("DONE: answered at the close")
    sums = (dest / planclose.SUMS).read_text(encoding="utf-8").splitlines()
    assert len(sums) == 6 and all(len(x.split("  ")[0]) == 64 for x in sums)
    fp = planclose.file_sha(dest / planclose.SUMS)
    assert planclose.recorded(tmp_path) == {f"closed/{dest.name}": fp}           # written into the next plan
    assert planclose.head(tmp_path / planclose.OPEN_PAGE)["start"] == "2026-12-26"
    assert planclose.check(tmp_path)[0] == 0


def test_no_row_is_carried_without_an_answer(tmp_path, capsys, monkeypatch):
    plan_of(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert planclose.main(["close", "--repo", str(tmp_path)]) == 2
    answers = tmp_path / "a.txt"
    answers.write_text("G1.3: carry\n", encoding="utf-8")
    assert planclose.main(["close", "--repo", str(tmp_path), "--answers", str(answers)]) == 2
    assert "G1.4" in capsys.readouterr().out
    assert not (tmp_path / planrows.CLOSED).exists()
    answers.write_text("G1.3: carry\n*: carry\n", encoding="utf-8")
    assert planclose.main(["close", "--repo", str(tmp_path), "--answers", str(answers), "--who", "zero"]) == 0
    assert len(planclose.closed_plans(tmp_path)) == 1
    with pytest.raises(planrows.RowError):
        answers.write_text("G1.3: maybe\n", encoding="utf-8")
        planclose.read_answers(answers)


def test_the_person_answers_per_row_and_A_carries_the_rest(tmp_path):
    plan_of(tmp_path)
    rows = planclose.unfinished(tmp_path)
    said = iter(["f", "A"])
    got = planclose.ask_each(rows, [], ask=lambda _p: next(said), say=lambda *_: None)
    assert got == {"G1.3": "done", "G1.4": "carry", "G1.5": "carry"}
    said = iter(["c", "q"])
    assert planclose.ask_each(rows, [], ask=lambda _p: next(said), say=lambda *_: None) is None


def test_the_review_shows_the_plain_line_the_day_and_the_proof(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    plan_of(tmp_path)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "G1.3: half of it")
    lines = planclose.review_lines(tmp_path, planclose.unfinished(tmp_path))
    first = next(x for x in lines if x.startswith("G1.3"))
    assert "carry me" in first and "written 20" in first
    assert any("proof:" in x and "G1.3: half of it" in x for x in lines)
    assert any("no commit names this row" in x for x in lines)


def closed(tmp_path):
    plan_of(tmp_path)
    return planclose.close(tmp_path, {"G1.3": "carry", "G1.4": "done", "G1.5": "dropped"}, "t", today="2026-12-26")


@pytest.mark.parametrize("harm, word", [
    (lambda d: (d / "rows" / "G1.1.md").write_text("changed", encoding="utf-8"), "changed: "),
    (lambda d: (d / "rows" / "G9.9.md").write_text("new", encoding="utf-8"), "added: "),
    (lambda d: (d / "rows" / "G1.2.md").unlink(), "removed: ")])
def test_check_names_the_file_of_a_changed_closed_plan(tmp_path, harm, word):
    dest = closed(tmp_path)
    harm(dest)
    rc, lines = planclose.check(tmp_path)
    assert rc == 3 and any(word.strip(": ") in x and "rows/G" in x for x in lines)


def test_a_rewritten_sums_list_differs_from_the_fingerprint_of_the_next_plan(tmp_path):
    dest = closed(tmp_path)
    (dest / "rows" / "G1.1.md").write_text("changed", encoding="utf-8")
    planclose.write_sums(dest)                                   # the list made to match: the fingerprint still tells
    rc, lines = planclose.check(tmp_path)
    assert rc == 3 and any(planclose.SUMS in x and "differs" in x for x in lines)


def test_the_push_gate_refuses_a_change_in_a_closed_plan_and_lets_a_new_one_in(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    dest = closed(tmp_path)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "closed")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tmp_path, "checkout", "-qb", "work")
    row(tmp_path, "G2.1", "DONE: x", planrows.DONE)
    planclose.close(tmp_path, {"G1.3": "carry"}, "t", today="2026-12-27")       # a NEW closed plan: allowed
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "close the second plan")
    assert planclose.closed_gate(tmp_path) is None
    (dest / "rows" / "G1.1.md").write_text("changed", encoding="utf-8")
    git(tmp_path, "commit", "-qam", "edit a closed row")
    said = planclose.closed_gate(tmp_path)
    assert said and "G1.1.md" in said and "FIX:" in said


def test_the_push_gate_refuses_a_finished_row_left_in_rows(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    row(tmp_path, "G1.1", "OPEN")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    row(tmp_path, "G1.1", "DONE: x")
    git(tmp_path, "commit", "-qam", "done in place")
    said = planclose.stray_gate(tmp_path)
    assert said and "G1.1" in said and "plan row G1.1" in said


def test_a_gate_that_cannot_read_git_is_not_checked(tmp_path):
    assert planclose.closed_gate(tmp_path).startswith("NOT CHECKED")
    assert planclose.stray_gate(tmp_path).startswith("NOT CHECKED")


def test_the_last_finished_row_closes_the_plan_in_the_step_that_finishes_it(tmp_path):
    row(tmp_path, "G1.1", "DONE: x", planrows.DONE)
    row(tmp_path, "G1.2", "OPEN")
    planrows.put("G1.2", state="DONE: y", root=tmp_path)
    assert not planclose.closed_plans(tmp_path)                  # no OPEN.md: the plan cannot close
    planrows.put("G1.2", state="OPEN", root=tmp_path)
    planclose.write_open_page(tmp_path, "2026-12-01", [])
    planrows.put("G1.2", state="DONE: y", root=tmp_path)
    (dest, h), = planclose.closed_plans(tmp_path)
    assert h["rows"] == "2" and h["answered_by"].startswith("auto")
    assert planclose.check(tmp_path)[0] == 0


def test_left_shows_the_open_plan_first_and_lifetime_from_stored_counts(tmp_path, capsys):
    d = tmp_path / planrows.CLOSED / "2026-01-01_2026-02-01"
    d.mkdir(parents=True)
    (d / planclose.PAGE).write_text("---\nrows: 900\ndone: 880\ndropped: 20\ncarried: 3\n---\n", encoding="utf-8")
    row(tmp_path, "G2.1", "OPEN")
    assert masterplan.main(["left", "--repo", str(tmp_path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "1 left" in out[0] and out[1].startswith("closed plans: 1, 900 rows, 880 done, 20 dropped")
    assert "Closed plan 2026-01-01_2026-02-01: 900 rows" in masterplan.render(tmp_path)


def test_a_row_of_a_closed_plan_is_found_and_listed(tmp_path, capsys):
    dest = closed(tmp_path)
    assert planclose.find("G1.1", tmp_path) == dest / "rows" / "G1.1.md"
    assert planclose.find("G9.9", tmp_path) is None
    assert planclose.main(["closed", "--repo", str(tmp_path)]) == 0
    assert dest.name in capsys.readouterr().out


@pytest.mark.timeout(600)        # 5,000 files on a Windows runner: about 30 s on the L15, never a gate on time
def test_closing_5000_rows_keeps_time_and_memory_bounded(tmp_path):
    d = tmp_path / planrows.DONE
    d.mkdir(parents=True)
    body = "---\nstate: DONE: x\nplan: a line\n---\n" + "text " * 200 + "\n"
    for i in range(5000):
        (d / f"G9.{i}.md").write_text(body, encoding="utf-8")
    row(tmp_path, "G1.1", "OPEN")
    planclose.write_open_page(tmp_path, "2026-01-01", [])
    tracemalloc.start()
    t = time.perf_counter()
    dest = planclose.close(tmp_path, {"G1.1": "carry"}, "t", today="2026-12-26")
    rc = planclose.check(tmp_path)[0]
    took, peak = time.perf_counter() - t, tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(f"5000 rows: close + check {took:.2f} s, peak {peak / 1e6:.1f} MB")
    assert rc == 0 and len(list((dest / "rows").iterdir())) == 5001
    assert peak < 40e6
