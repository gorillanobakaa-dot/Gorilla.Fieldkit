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


# Rule ci.no-hand-run-test-script (row G19.544 step 2): no program of the harness imports a test module to run it by hand.
TEST_IMPORT = re.compile(r"^\s*(?:import|from)\s+(?:tests?\b|test_\w+)", re.M)


def importers(folder):
    return sorted(str(p.relative_to(folder)) for p in Path(folder).rglob("*.py")
                  if TEST_IMPORT.search(p.read_text(encoding="utf-8", errors="replace")))


def test_no_program_of_the_harness_imports_a_test_module():
    root = HERE.parent / "fieldkit"
    assert any(root.rglob("*.py")), "the folder scanned is the case: it must hold programs"
    assert importers(root) == []


def test_the_import_scan_sees_a_planted_test_import(tmp_path):
    (tmp_path / "run_tests.py").write_text("import test_x\ntest_x.test_a()\n", encoding="utf-8")
    (tmp_path / "ok.py").write_text("import os\n", encoding="utf-8")
    assert importers(tmp_path) == ["run_tests.py"]


# Rule code.no-word-search-in-a-command-line (row G19.544 step 2): no test looks for the bare word pytest in a whole command line.
WHOLE_LINE = re.compile(r"""["']pytest["']\s+(?:not\s+)?in\s+(?:["'] ["']\.join\(|cmdline|cmd_line|command_line)""")


def line_searchers(folder):
    return sorted(p.name for p in Path(folder).glob("test_*.py")
                  if p.name != Path(__file__).name and WHOLE_LINE.search(p.read_text(encoding="utf-8", errors="replace")))


def test_no_test_looks_for_the_bare_word_pytest_in_a_whole_command_line():
    assert any(HERE.glob("test_*.py")), "the folder scanned is the case: it must hold tests"
    assert line_searchers(HERE) == []


def test_the_command_line_scan_sees_a_planted_bare_word(tmp_path):
    (tmp_path / "test_x.py").write_text('assert "pytest" not in " ".join(argv)\n', encoding="utf-8")
    (tmp_path / "test_y.py").write_text('assert " -m pytest" not in " ".join(argv)\n', encoding="utf-8")
    assert line_searchers(tmp_path) == ["test_x.py"]
