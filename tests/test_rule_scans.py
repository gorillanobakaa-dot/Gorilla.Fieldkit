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
    root = HERE.parent / "fieldkit"
    assert any(root.rglob("*.py")), "the folder scanned is the case: it must hold programs"
    assert undefined_names(root) == []


def test_the_undefined_name_scan_sees_a_planted_name(tmp_path):
    (tmp_path / "bad.py").write_text("def f():\n    return missing_thing\n", encoding="utf-8")
    assert len(undefined_names(tmp_path)) == 1


# Rule code.no-process-wide-switch-left-on (row G19.544 step 2): a time limit goes with the call, never for the program.
def shared_limits(folder):
    return [f"{p.name}:{n}" for p in sorted(Path(folder).rglob("*.py"))
            for n, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
            if re.match(r"\s*(?:\w+\.)?setdefaulttimeout\(", ln)]


def test_no_program_sets_a_time_limit_for_the_whole_program():
    assert shared_limits(HERE.parent / "fieldkit") == []


def test_the_shared_limit_scan_sees_a_planted_one(tmp_path):
    (tmp_path / "bad.py").write_text("import socket\n\n\ndef f():\n    socket.setdefaulttimeout(3)\n", encoding="utf-8")
    assert shared_limits(tmp_path) == ["bad.py:5"]


# Rule owner.no-row-waits-for-a-second-device (row G19.544 step 2): no plan row's state waits for another computer.
OTHER_COMPUTER = re.compile(r"wait\w*[^.;]*\b(VAIO|MacBook|Mac|(second|other|another|borrowed|old) (computer|laptop|device|machine))\b", re.I)


def rows_waiting_for_a_device(folder):
    out = []
    for p in sorted(Path(folder).glob("*.md")):
        head = p.read_text(encoding="utf-8", errors="replace").split("---")[1:2]
        out += [p.name for ln in "".join(head).splitlines()
                if ln.startswith(("state:", "waits:")) and OTHER_COMPUTER.search(ln)]
    return out


def test_no_open_row_waits_for_another_computer():
    rows = HERE.parent / "docs" / "plan" / "rows"
    assert rows_waiting_for_a_device(rows) == []


def test_the_device_scan_sees_a_planted_row(tmp_path):
    (tmp_path / "A1.md").write_text("---\nstate: OPEN (waits for the old laptop)\nplan: A\n---\n# A1\n", encoding="utf-8")
    (tmp_path / "A2.md").write_text("---\nstate: OPEN (waits for the release)\nplan: A\n---\nan old laptop\n", encoding="utf-8")
    assert rows_waiting_for_a_device(tmp_path) == ["A1.md"]


# Rule ci.a-stand-in-takes-what-the-real-one-takes (row G19.544): the folder of the shared state is asked with and
# without a root; a stand-in that takes neither breaks the day a caller passes one, and only in the run of every test.
BARE_ROOT = re.compile(r"""\bstate_root["'],\s*lambda\s*:""")


def bare_root_stand_ins(folder):
    return [f"{p.name}:{n}" for p in sorted(Path(folder).rglob("*.py"))
            for n, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if BARE_ROOT.search(ln)]


def test_every_stand_in_for_the_state_folder_takes_a_root():
    assert bare_root_stand_ins(HERE) == []


def test_the_stand_in_scan_sees_a_planted_one(tmp_path):
    line = 'monkeypatch.setattr(settings, "state_root", ' + "lambda{}: tmp_path)\n"
    (tmp_path / "bad.py").write_text(line.format(" root=None") + line.format(""), encoding="utf-8")
    assert bare_root_stand_ins(tmp_path) == ["bad.py:2"]


# Rule code.every-program-fits-the-old-laptop (owner, 2026-12-30): no NEW code loads a whole file for its last lines.
# tests/whole_file_tail_baseline.txt holds the old places as `FILE COUNT`; the list only shrinks.
WHOLE_FILE_TAIL = re.compile(r"""(?:\.read_text\([^()]*\)|\.read\(\)(?:\.decode\([^()]*\))?)\.(?:r?strip\(\)\.)?splitlines\(\)\[-"""
                             r"""|\.readlines\(\)\[-""")


def whole_file_tails(folder):
    found = {}
    for p in sorted(Path(folder).rglob("*.py")):
        n = len(WHOLE_FILE_TAIL.findall(p.read_text(encoding="utf-8", errors="replace")))
        if n:
            found[p.relative_to(folder).as_posix()] = n
    return found


def test_no_new_code_loads_a_whole_file_for_its_last_lines():
    rows = (HERE / "whole_file_tail_baseline.txt").read_text(encoding="utf-8").splitlines()
    known = {name: int(n) for name, n in (r.split() for r in rows)}
    now = whole_file_tails(HERE.parent / "fieldkit")
    more = [f for f, n in now.items() if n > known.get(f, 0)]
    assert not more, f"read the end only: fieldkit.core.filecache.tail_lines(path, n) (4 GB laptop, slow disk): {more}"
    gone = [f for f, n in known.items() if n > now.get(f, 0)]
    assert not gone, f"repaired: lower or remove these lines in tests/whole_file_tail_baseline.txt: {gone}"


def test_the_whole_file_scan_sees_planted_ones(tmp_path):
    (tmp_path / "a.py").write_text('x = p.read_text(encoding="utf-8").splitlines()[-' + "5:]\ny = f.readlines()[-" + "n:]\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("x = f.read().strip().splitlines()[-" + "1]\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("x = filecache.tail_lines(p, 5)\ny = out.splitlines()[-1]\n", encoding="utf-8")
    assert whole_file_tails(tmp_path) == {"a.py": 2, "b.py": 1}
