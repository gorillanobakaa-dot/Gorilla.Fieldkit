import sys
from pathlib import Path

from fieldkit.method import codelimits


def _table(tmp_path: Path) -> Path:
    t = tmp_path / "limits.yaml"
    t.write_text("binaries:\n  demo:\n    linux: 100\n    windows: 100\n", encoding="utf-8")
    return t


def test_size_under_cap_passes(tmp_path):
    b = tmp_path / "b"
    b.write_bytes(b"x" * 100)
    assert codelimits.check_size("demo", b, _table(tmp_path))[0]


def test_padded_binary_fails(tmp_path):
    b = tmp_path / "b"
    b.write_bytes(b"x" * 101)
    ok, line = codelimits.check_size("demo", b, _table(tmp_path))
    assert not ok and "over the cap" in line


def test_unknown_binary_has_no_cap(tmp_path):
    b = tmp_path / "b"
    b.write_bytes(b"x")
    assert not codelimits.check_size("other", b, _table(tmp_path))[0]


def test_real_table_has_gorilla_hook():
    assert codelimits.cap_for("gorilla-hook", system="linux") and codelimits.cap_for("gorilla-hook", system="windows")


def test_the_command_line_ci_types_answers(tmp_path, capsys):
    """2026-12-23: the word count was one off, so the CI step printed its usage and failed a batch of 40."""
    b = tmp_path / "b"
    b.write_bytes(b"x")
    assert codelimits.main(["size", "gorilla-hook", str(b)]) == 0 and "cap" in capsys.readouterr().out
    assert codelimits.main(["size", "gorilla-hook"]) == 2


def _memory_table(tmp_path: Path) -> Path:
    t = tmp_path / "limits.yaml"
    t.write_text("memory:\n  demo: {linux: 100000000, windows: 100000000}\n", encoding="utf-8")
    return t


def test_a_run_that_holds_too_much_memory_fails_and_a_small_one_passes(tmp_path):
    small = codelimits.check_memory("demo", [sys.executable, "-c", "pass"], _memory_table(tmp_path), system="linux")
    big = codelimits.check_memory("demo", [sys.executable, "-c", "b'1' * 200_000_000"], _memory_table(tmp_path), system="linux")
    assert small[0], small
    assert not big[0] and "at its peak" in big[1], big


def test_the_memory_of_the_program_that_asks_is_not_counted(tmp_path):
    ballast = b"1" * 150_000_000                               # over the cap, held by this test and not by the run
    small = codelimits.check_memory("demo", [sys.executable, "-c", "pass"], _memory_table(tmp_path), system="linux")
    assert len(ballast) and small[0], small


def test_a_run_that_fails_or_has_no_cap_is_never_a_pass(tmp_path):
    t = _memory_table(tmp_path)
    assert not codelimits.check_memory("demo", [sys.executable, "-c", "raise SystemExit(4)"], t, system="linux")[0]
    assert not codelimits.check_memory("other", [sys.executable, "-c", "pass"], t, system="linux")[0]
