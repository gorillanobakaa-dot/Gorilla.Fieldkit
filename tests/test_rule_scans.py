"""Rule ci.one-name-one-thing-in-a-test-file (row G19.544 step 2): no NEW test file names a top-level constant PLAN, LOG, TEXT or BASE.
The files that still do are in tests/general_constant_baseline.txt, a list that only shrinks."""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
GENERAL = re.compile(r"^(PLAN|LOG|TEXT|BASE)\s*=", re.M)


def offenders(folder=HERE):
    return sorted(p.name for p in Path(folder).glob("test_*.py")
                  if GENERAL.search(p.read_text(encoding="utf-8", errors="replace")))


def test_no_new_test_file_gives_a_constant_a_general_name():
    known = set((HERE / "general_constant_baseline.txt").read_text(encoding="utf-8").split())
    assert known, "the baseline is the case: it must name the old files"
    new = [n for n in offenders() if n not in known]
    assert not new, f"name the constant after what it holds (PLAN_TABLE_TEXT), not PLAN/LOG/TEXT/BASE: {new}"


def test_the_scan_sees_a_planted_general_name(tmp_path):
    (tmp_path / "test_x.py").write_text("PLAN = 1\n", encoding="utf-8")
    (tmp_path / "test_y.py").write_text("PLAN_TABLE_TEXT = 1\n", encoding="utf-8")
    assert offenders(tmp_path) == ["test_x.py"]
