"""A test's example row never depends on what main holds today (2026-12-26: the plan close moved G15.4 and the
tests that name it went red right after the merge, having been green before it)."""
from pathlib import Path

from fieldkit.lifecycle import brieflint

ROOT = Path(__file__).resolve().parents[1]


def _row(folder, ident):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{ident}.md").write_text(f"---\nstate: OPEN\nplan: a row\n---\ntext\n", encoding="utf-8")


def test_a_row_of_a_closed_plan_is_no_row_a_job_may_start_for(tmp_path):
    """The program's own rule, in a plan of the test's own: an open row is known, a closed plan's row is refused."""
    _row(tmp_path / "docs" / "plan" / "rows", "G1.1")
    _row(tmp_path / "docs" / "plan" / "closed" / "2026-01-01--2026-01-02" / "rows", "G9.9")
    refused = [m for sev, m in brieflint.lint("Do it.", str(tmp_path), plan="G9.9") if sev == "refuse"]
    assert any("plan id G9.9 is not a row of the master plan" in m for m in refused)
    assert not any("is not a row of the master plan" in m for _, m in brieflint.lint("Do it.", str(tmp_path), plan="G1.1"))


def test_the_example_rows_of_the_tests_are_rows_a_closed_plan_keeps():
    """G15.4 is the example the refusal itself gives. It lives in a closed plan, which never changes, so a test that
    names it stays green whatever the open plan and main hold."""
    kept = sorted(ROOT.glob("docs/plan/closed/*/rows/G15.4.md"))
    assert kept and not (ROOT / "docs" / "plan" / "rows" / "G15.4.md").exists()
    ids, _ = brieflint.plan_ids(ROOT)
    assert {"G15.4", "G12.6"} <= ids
    assert not any("is not a row of the master plan" in m for _, m in brieflint.lint("Do it.", str(ROOT), plan="G15.4"))


def test_the_tests_do_not_ask_git_what_main_holds(monkeypatch):
    """A test's answer must be the same before and after a merge: for this repository git is not started."""
    from fieldkit import proc

    def no_git(cmd, **kw):
        raise AssertionError(f"a test asked git for the rows of main: {cmd}")

    monkeypatch.setattr(proc, "run", no_git)
    assert "G15.4" in brieflint.upstream_rows(ROOT)
