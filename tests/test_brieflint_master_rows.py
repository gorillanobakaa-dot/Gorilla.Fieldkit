"""A master plan row without a dot (F5) is a plan id, like a dotted one (G12.6)."""
from pathlib import Path

from fieldkit.lifecycle import brieflint


def _plan(tmp_path, monkeypatch, body):
    plan = tmp_path / "MASTER.md"
    plan.write_text(body, encoding="utf-8")
    monkeypatch.setattr(brieflint, "master_plans", lambda: [Path(plan)])


def test_an_undotted_master_plan_row_is_a_plan_id(tmp_path, monkeypatch):
    _plan(tmp_path, monkeypatch, "| Row | What |\n|---|---|\n| F5 | Run each harness for real |\n| **G12.6** | KPIs |\n")
    assert {"F5", "G12.6"} <= brieflint.master_ids(tmp_path)
    msgs = [m for _, m in brieflint.lint("Finish row F5 of the master plan.", root=tmp_path)]
    assert not any("names no plan id" in m for m in msgs)


def test_a_table_header_is_not_a_plan_id(tmp_path, monkeypatch):
    _plan(tmp_path, monkeypatch, "| Row | What |\n|---|---|\n")
    assert brieflint.master_ids(tmp_path) == set()


def test_new_tool_brief_without_overlaps_warns():
    from fieldkit.lifecycle import brieflint as b
    assert b.new_tool_without_overlaps("Build a new tool that sorts photos.")
    assert not b.new_tool_without_overlaps("Build a new tool. Overlaps: fieldkit tools find photos shows x, y.")
    assert not b.new_tool_without_overlaps("Fix the parser.")


def test_brief_without_real_question_is_refused():
    from fieldkit.lifecycle import brieflint as b
    assert not b.has_real_question("Finish row G12.6.\nTHE REAL QUESTION: x")
    assert not b.has_real_question("THE REAL QUESTION:\n")
    assert b.has_real_question("# Title\nTHE REAL QUESTION: does it ship?\nWork.")
    msgs = [m for s, m in b.lint("Finish row G12.6.", plan="G12.6", need_question=True) if s == "refuse"]
    assert any("REAL QUESTION" in m for m in msgs)
    assert not any("REAL QUESTION" in m for s, m in b.lint("Finish row G12.6.", plan="G12.6"))
