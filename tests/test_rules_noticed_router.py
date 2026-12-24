"""Rules of the tool router that a proof run once broke without any test noticing (G17.107)."""
import re

from fieldkit.autopilot import toolrouter as tr


def test_a_search_for_the_word_pytest_is_not_a_test_run():
    assert tr.local_tests_refusal("grep -e -- pytest docs.md", {}) is None
    assert tr.local_tests_refusal("grep -e -- pytest docs.md; pytest -q", {}) is not None


def test_an_escaped_separator_stays_inside_one_statement():
    assert tr._split_top(r"echo a\;b") == [(r"echo a\;b", "")]
    assert tr._split_top("echo a;b") == [("echo a", ";"), ("b", "")]


def test_a_shell_c_script_is_judged_as_a_command():
    assert tr.heavy_refusal('bash -c "pytest -q tests"', platform="win32") is tr.HEAVY_GUARD
    assert tr.heavy_refusal('bash -c "echo hi"', platform="win32") is None


def test_a_search_statement_is_data_except_for_the_search_row():
    pat = re.compile(r"grep|Get-FileHash")
    assert tr._hit("other-row", pat, "grep -n Get-FileHash f") is False
    assert tr._hit("text-search-in-tree", pat, "grep -n Get-FileHash f") is True


def test_python_c_code_is_judged_like_a_shell_script():
    pat = re.compile(r"robocopy")
    assert tr._hit("other-row", pat, 'python -c "robocopy a b"') is True
    assert tr._hit("other-row", pat, 'python -c "print(1)"') is False
