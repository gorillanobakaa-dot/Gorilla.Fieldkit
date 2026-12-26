"""The push gate short-waits: the count of short fixed waits, on the test files a change touches (G19.192)."""
from types import SimpleNamespace

from fieldkit.method import shortwaits

CENSUS_TEXT = 'ALLOWANCES = {\n    "test_old.py": 1,\n}\n'
WAIT = "def test_x():\n    run(x, timeout=3)\n"


def _tree(tmp_path, files):
    (tmp_path / "tests").mkdir()
    (tmp_path / shortwaits.CENSUS).write_text(CENSUS_TEXT, encoding="utf-8")
    for name, text in files.items():
        (tmp_path / "tests" / name).write_text(text, encoding="utf-8")
    listed = "".join(f"tests/{n}\n" for n in files) + shortwaits.CENSUS + "\ntests/data.yaml\n"
    return lambda *a, **k: SimpleNamespace(returncode=0, stdout=listed, stderr="")


def test_a_new_test_file_with_a_short_fixed_wait_is_refused_at_the_push_and_named(tmp_path):
    """2026-12-26: a new test file with `timeout=3` passed every push gate and turned its pull request red in CI."""
    run = _tree(tmp_path, {"test_new.py": WAIT, "test_fine.py": "def test_y():\n    run(x, timeout=60)\n"})
    said = shortwaits.gate(tmp_path, run=run)
    assert said == "tests/test_new.py has 1 fixed wait(s) of 10 seconds or less (0 allowed)"


def test_a_file_within_its_allowance_passes_and_one_over_it_does_not(tmp_path):
    run = _tree(tmp_path, {"test_old.py": WAIT})
    assert shortwaits.gate(tmp_path, run=run) is None
    (tmp_path / "tests" / "test_old.py").write_text(WAIT + "    run(y, timeout=2)\n", encoding="utf-8")
    assert "test_old.py has 2 fixed wait(s)" in shortwaits.gate(tmp_path, run=run) and "(1 allowed)" in shortwaits.gate(tmp_path, run=run)


def test_without_the_count_or_without_git_the_gate_leaves_it_to_ci(tmp_path):
    run = _tree(tmp_path, {"test_new.py": WAIT})
    refused = lambda *a, **k: SimpleNamespace(returncode=128, stdout="", stderr="not a repository")  # noqa: E731
    assert shortwaits.gate(tmp_path, run=refused) is None
    (tmp_path / shortwaits.CENSUS).unlink()
    assert shortwaits.gate(tmp_path, run=run) is None


def test_the_gate_is_in_the_push_gates_with_the_census_it_reads():
    from fieldkit.core.settings import load_yaml
    rows = load_yaml((shortwaits.Path(shortwaits.__file__).parent / "preflight.yaml").read_text(encoding="utf-8"))["gates"]
    row = next(g for g in rows if g["id"] == "short-waits")
    assert row["fn"] == "fieldkit.method.shortwaits:gate" and row["at"] == "push"
    assert (shortwaits.Path(shortwaits.__file__).parents[2] / shortwaits.CENSUS).is_file()
