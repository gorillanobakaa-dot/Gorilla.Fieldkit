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
