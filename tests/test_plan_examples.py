"""A row a closed plan keeps is still a row a job may name (2026-12-26: the plan close moved G12.6 and G15.4; the
keeper's standing jobs and some twenty test files name them, and all were refused right after the merge, having been
green before it because one reader took the rows of the old origin/main)."""
from pathlib import Path

import yaml

from fieldkit.lifecycle import brieflint

ROOT = Path(__file__).resolve().parents[1]
NOT_A_ROW = "is not a row of the master plan"


def _row(folder, ident):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{ident}.md").write_text("---\nstate: OPEN\nplan: a row\n---\ntext\n", encoding="utf-8")


def _refused(root, ident):
    return any(NOT_A_ROW in m for sev, m in brieflint.lint("Do it.", str(root), plan=ident) if sev == "refuse")


def test_a_job_may_name_a_row_of_the_open_plan_or_of_a_closed_one_and_no_other(tmp_path):
    _row(tmp_path / "docs" / "plan" / "rows", "G1.1")
    _row(tmp_path / "docs" / "plan" / "closed" / "2026-01-01--2026-01-02" / "rows", "G9.9")
    assert not _refused(tmp_path, "G1.1") and not _refused(tmp_path, "G9.9")
    assert _refused(tmp_path, "G7.7")
    assert brieflint.plan_id_of("PLAN ITEM: G9.9", tmp_path) == "G9.9"


def test_the_keeper_rules_and_the_example_row_are_known_without_asking_main(monkeypatch):
    """The answer must be the same before and after a merge: with nothing read from origin/main, every row a keeper
    rule names and the example the refusal itself gives (G15.4) are rows."""
    monkeypatch.setattr(brieflint, "upstream_rows", lambda root: set())
    ids, _ = brieflint.plan_ids(ROOT)
    rules = yaml.safe_load((ROOT / "fieldkit/lifecycle/keeper.yaml").read_text(encoding="utf-8"))["rules"]
    named = {r["plan"] for r in rules.values() if r.get("plan")}
    assert named and named <= ids, sorted(named - ids)
    assert "G15.4" in ids and not _refused(ROOT, "G15.4")
