"""G18.18 (L44): the output trimmer leaves exact slices and gate output whole."""
from fieldkit.tokens import trim

BIG = "\n".join(f"line {i}" for i in range(400))


def _ev(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "tool_response": {"stdout": BIG, "stderr": ""}}


def test_exact_reads_and_gates_are_not_trimmed():
    for cmd in ("sed -n '1,400p' f.py", "head -n 400 f.py", "tail -300 f.py", "cat f | head -200",
                "fieldkit privacy scan . --git", "fieldkit sitrep check R.md"):
        assert trim.hook(_ev(cmd)) is None, cmd


def test_a_gate_stays_whole_by_its_short_name_and_its_full_path():
    """G18.50: `fk privacy scan` and `python -m fieldkit ship preflight` are the same gates as the spellings above; their
    output was still cut. A word that only starts like the short name is not a gate."""
    for cmd in ("fk privacy scan . --git", "fk sitrep check R.md", "python -m fieldkit ship preflight", "fk preflight",
                "cd repo && fk integration check --repo . --changed main"):
        assert trim.hook(_ev(cmd)) is None, cmd
    assert trim.hook(_ev("fkx privacy scan .")) is not None
    assert trim.hook(_ev("fk ship status")) is not None


def test_other_long_output_is_still_trimmed():
    assert trim.hook(_ev("git log --stat")) is not None
    assert trim.hook(_ev("cat big.txt")) is not None
