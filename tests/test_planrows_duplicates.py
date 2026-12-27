"""G13.13: a plan table never holds the same row id twice (hand-numbered clashes hid work)."""
from fieldkit import planrows

TWICE = "| Step | What | State |\n|---|---|---|\n| G9.19 | a | OPEN |\n| G9.20 | b | OPEN |\n| G9.19 | c | DONE |\n"


def test_duplicates_found():
    assert planrows.duplicates(TWICE) == ["G9.19"]


def test_unique_rows_pass():
    assert planrows.duplicates(TWICE.replace("| G9.19 | c", "| G9.21 | c")) == []


def test_check_plans_refuses(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / planrows.DEFAULT).write_text(TWICE, encoding="utf-8")
    rc, lines = planrows.check_plans(tmp_path)
    assert rc == 3 and "G9.19" in lines[0]


def test_check_plans_clean(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / planrows.DEFAULT).write_text(TWICE.replace("| G9.19 | c", "| G9.21 | c"), encoding="utf-8")
    assert planrows.check_plans(tmp_path)[0] == 0


def test_real_plans_have_no_duplicate_ids():
    rc, lines = planrows.check_plans()
    assert rc == 0, lines


def _row(root, folder, ident, state):
    (root / folder).mkdir(parents=True, exist_ok=True)
    (root / folder / f"{ident}.md").write_text(planrows.render({"state": state, "plan": "x", "text": "t"}), encoding="utf-8")


def test_one_number_in_both_folders_is_refused_by_the_check_and_the_push_gate(tmp_path):
    """G19.187: two branches each took G19.184; main held it finished, the branch held it open, nothing said so."""
    _row(tmp_path, planrows.FOLDER, "G9.1", "OPEN")
    _row(tmp_path, planrows.DONE_FOLDER, "G9.2", "DONE (PR #3)")
    assert planrows.twice(tmp_path) == [] and planrows.check_plans(tmp_path)[0] == 0
    _row(tmp_path, planrows.FOLDER, "G9.2", "OPEN")
    assert planrows.twice(tmp_path) == ["G9.2"]
    rc, lines = planrows.check_plans(tmp_path)
    assert rc == 3 and "G9.2 lie in both" in lines[0] and "next free number" in lines[0]
    found = planrows.place_gate(tmp_path, run=lambda *a, **k: type("R", (), {"returncode": 0, "stdout": ""})())
    assert found and "G9.2" in found and "git mv" in found


def test_a_row_id_another_open_pull_request_adds_is_refused_with_the_next_free_id(tmp_path):
    """G19.219: two open branches each added G19.205; only the second merge showed it."""
    _row(tmp_path, planrows.FOLDER, "G19.204", "OPEN")
    prs = {"G19.205": [41], "G19.206": [41]}
    assert planrows.clash_gate(tmp_path, ["docs/plan/done/G19.205.md"], prs, own=42).count("#41") == 1
    msg = planrows.clash_gate(tmp_path, ["docs/plan/done/G19.205.md"], prs, own=42)
    assert "G19.205" in msg and "G19.207" in msg
    assert planrows.clash_gate(tmp_path, ["docs/plan/done/G19.205.md"], prs, own=41) is None
    assert planrows.clash_gate(tmp_path, ["docs/plan/rows/G19.300.md"], prs) is None


def test_open_pr_rows_reads_added_row_files_and_none_when_gh_fails():
    import json
    import types
    out = json.dumps([{"number": 7, "files": [{"path": "docs/plan/rows/G1.2.md", "additions": 3},
                                               {"path": "fieldkit/x.py", "additions": 1}]}])
    ok = lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=out)
    bad = lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="")
    assert planrows.open_pr_rows(".", ok) == {"G1.2": [7]}
    assert planrows.open_pr_rows(".", bad) is None
