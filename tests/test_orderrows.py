"""G17.31: an owner order must name a plan row (mistake order.kept-in-brief-not-plan)."""
from fieldkit import masterplan
from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import brieflint
from fieldkit.method import orderrows

BAD = "THE REAL QUESTION: x\n\n## Owner addition\nOne tool for sessions.\n"
GOOD = "## Owner addition (row G17.29)\nOne tool for sessions.\n"


def test_unrowed_order_found_and_rowed_passes():
    assert orderrows.unrowed(BAD) == ["Owner addition"]
    assert orderrows.unrowed(GOOD) == []
    assert orderrows.unrowed("## Notes\nnothing") == []


def test_task_start_lint_refuses_unrowed_order():
    msgs = [m for sev, m in brieflint.lint(BAD, ".", plan="G17.31") if sev == "refuse"]
    assert any("names no plan row" in m for m in msgs)
    assert not any("names no plan row" in m for _, m in brieflint.lint(GOOD, ".", plan="G17.31"))


def test_router_warns_on_write_to_briefs():
    call = {"tool_name": "Write", "tool_input": {"file_path": "C:/x/state/briefs/a.md", "content": BAD}}
    out = toolrouter._order_warn(call)
    assert "WARNING" in out["hookSpecificOutput"]["permissionDecisionReason"]
    call["tool_input"]["content"] = GOOD
    assert not toolrouter._order_warn(call)


def test_master_check_lists_unrowed_brief(tmp_path):
    (tmp_path / "state" / "briefs").mkdir(parents=True)
    (tmp_path / "state" / "briefs" / "a.md").write_text(BAD, encoding="utf-8")
    assert orderrows.in_briefs(tmp_path) == [("state/briefs/a.md", ["Owner addition"])]
    code, lines = masterplan.check(tmp_path)
    assert code == 3 and any("state/briefs/a.md" in ln for ln in lines)


def test_a_made_up_row_id_is_not_a_row(tmp_path):
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    (tmp_path / "docs" / "plan" / "rows" / "G1.1.md").write_text("x", encoding="utf-8")
    made_up = "## Owner order\nSee row Z99.9.\n"
    assert orderrows.unrowed(made_up, tmp_path) == ["Owner order"]
    assert orderrows.unrowed("## Owner order\nSee row G1.1.\n", tmp_path) == []


def test_the_plan_rows_are_read_once_for_all_briefs(tmp_path, monkeypatch):
    (tmp_path / "state" / "briefs").mkdir(parents=True)
    for i in range(5):
        (tmp_path / "state" / "briefs" / f"{i}.md").write_text(BAD, encoding="utf-8")
    reads = []
    monkeypatch.setattr(orderrows, "known_rows", lambda root=None: reads.append(1) or {"G17.31"})
    assert len(orderrows.in_briefs(tmp_path)) == 5 and len(reads) == 1
    assert orderrows.unrowed("## Notes\nno order here") == [] and len(reads) == 1      # a hook reads nothing for this
