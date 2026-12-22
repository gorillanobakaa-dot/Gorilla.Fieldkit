"""A row merged on GitHub is a row even when this checkout is behind (Zero 2026-12-15)."""
import subprocess

from fieldkit.lifecycle import brieflint


def _git(root, *a):
    subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)


def test_a_row_only_on_origin_main_is_known(tmp_path):
    up = tmp_path / "up"
    (up / "docs" / "plan" / "rows").mkdir(parents=True)
    (up / "docs" / "plan" / "rows" / "Z9.1.md").write_text("Z9.1 a row\n", encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main", str(up))
    _git(up, "add", "-A")
    _git(up, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "row")
    down = tmp_path / "down"
    _git(tmp_path, "clone", "-q", str(up), str(down))
    (down / "docs" / "plan" / "rows" / "Z9.1.md").unlink()      # the local checkout lacks the file
    assert "Z9.1" in brieflint.upstream_rows(down)
    assert "Z9.1" in brieflint.plan_ids(down)[0]


def test_no_git_means_no_upstream_rows(tmp_path):
    assert brieflint.upstream_rows(tmp_path / "nowhere") == set()


def test_g18_26_a_retired_plan_id_does_not_pass(tmp_path):
    """G18.26: with rows present, an id found only in the retired HARNESS-PLAN.md is not a plan id."""
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    (tmp_path / "docs" / "plan" / "rows" / "G1.1.md").write_text("row\n", encoding="utf-8")
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text("| Q77 | old |\n", encoding="utf-8")
    ids = brieflint.plan_ids(tmp_path)[0]
    assert "G1.1" in ids and "Q77" not in ids
