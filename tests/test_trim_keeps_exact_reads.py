"""G18.18 (L44): the output trimmer leaves exact slices and gate output whole."""
from fieldkit.tokens import trim

BIG = "\n".join(f"line {i}" for i in range(400))


def _ev(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "tool_response": {"stdout": BIG, "stderr": ""}}


def test_exact_reads_and_gates_are_not_trimmed():
    for cmd in ("sed -n '1,400p' f.py", "head -n 400 f.py", "tail -300 f.py", "cat f | head -200",
                "fieldkit privacy scan . --git", "fieldkit sitrep check R.md"):
        assert trim.hook(_ev(cmd)) is None, cmd


def test_other_long_output_is_still_trimmed():
    assert trim.hook(_ev("git log --stat")) is not None
    assert trim.hook(_ev("cat big.txt")) is not None
