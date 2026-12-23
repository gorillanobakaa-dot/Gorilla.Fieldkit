"""G18.26 (L22): `task start` no longer takes an id of the retired HARNESS-PLAN as a plan row."""
from fieldkit.lifecycle import brieflint


def _tree(tmp_path, rows):
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    for r in rows:
        (tmp_path / "docs" / "plan" / "rows" / f"{r}.md").write_text("x\n", encoding="utf-8")
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text("| P5 | old row |\\n".replace("\\n", "\n"), encoding="utf-8")


def test_retired_plan_id_is_not_a_row(tmp_path):
    _tree(tmp_path, ["Z9.1"])
    ids, _ = brieflint.plan_ids(tmp_path)
    assert "Z9.1" in ids and "P5" not in ids


def test_retired_plan_is_the_fallback_without_rows(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text("| P5 | old row |\n", encoding="utf-8")
    assert "P5" in brieflint.plan_ids(tmp_path)[0]
