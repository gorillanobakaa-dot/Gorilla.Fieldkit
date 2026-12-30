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


# Rules tool.a-proof-runs-every-test-file-of-its-plan and code.tests-are-code-too (row G19.544 step 2):
# every test file or test a proof list names exists, in the header command and in each row's `tests:`.
HEADER_FILE = re.compile(r"[\w/.-]+\.py")


def missing_tests(folder):
    import yaml
    out = []
    for f in sorted(Path(folder).glob("*_mutations.yaml")):
        text = f.read_text(encoding="utf-8", errors="replace")
        names = [t for line in text.splitlines() if line.startswith("#") and "pytest" in line
                 for t in HEADER_FILE.findall(line) if t.startswith("tests/")]
        for row in yaml.safe_load(text) or []:
            ts = row.get("tests") or [] if isinstance(row, dict) else []
            names += [t.split("::")[0] for t in ([ts] if isinstance(ts, str) else ts)]
        out += [f"{f.name}: {n}" for n in names if not (Path(folder).parent / n).exists()]
    return out


def test_every_proof_list_names_test_files_that_exist():
    assert any(HERE.glob("*_mutations.yaml")), "the folder scanned is the case: it must hold proof lists"
    assert missing_tests(HERE) == []


def test_the_proof_list_scan_sees_a_planted_missing_file(tmp_path):
    t = tmp_path / "tests"
    t.mkdir()
    (t / "test_real.py").write_text("", encoding="utf-8")
    (t / "x_mutations.yaml").write_text(
        "# fieldkit mutate --plan x -- python -m pytest tests/test_real.py tests/test_gone.py\n"
        "- file: a.py\n  tests: [tests/test_real.py::test_a, tests/test_nope.py::test_b]\n", encoding="utf-8")
    assert missing_tests(t) == ["x_mutations.yaml: tests/test_gone.py", "x_mutations.yaml: tests/test_nope.py"]


# Rule code.a-missing-import-is-repaired-where-the-name-is-used (row G19.544 step 2): no program names an undefined name.
def undefined_names(folder):
    import io
    from pyflakes import api, reporter
    out, err = io.StringIO(), io.StringIO()
    for p in sorted(Path(folder).rglob("*.py")):
        api.checkPath(str(p), reporter.Reporter(out, err))
    return [ln for ln in out.getvalue().splitlines() if "undefined name" in ln]


def test_no_program_of_the_harness_names_an_undefined_name():
    import pytest
    pytest.importorskip("pyflakes")
    root = HERE.parent / "fieldkit"
    assert any(root.rglob("*.py")), "the folder scanned is the case: it must hold programs"
    assert undefined_names(root) == []


def test_the_undefined_name_scan_sees_a_planted_name(tmp_path):
    import pytest
    pytest.importorskip("pyflakes")
    (tmp_path / "bad.py").write_text("def f():\n    return missing_thing\n", encoding="utf-8")
    assert len(undefined_names(tmp_path)) == 1
