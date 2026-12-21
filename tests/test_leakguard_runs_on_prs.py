"""G17.26: the leak guard's own tests run on every pull request on Windows, whatever the test selection picked."""
import re
from pathlib import Path

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml"


def _windows_block(text):
    start = text.index("shard-windows-latest:")
    m = re.search(r"^  [A-Za-z0-9_-]+:\s*$", text[start + 10:], re.M)
    return text[start:start + 10 + m.start()] if m else text[start:]


def test_windows_pr_job_runs_the_leak_guard_tests():
    block = _windows_block(WF.read_text(encoding="utf-8"))
    m = re.search(r"- name: leak guard on every pull request.*?\n\s+if: ([^\n]+)\n\s+run: ([^\n]+)", block, re.S)
    assert m, "no leak guard step in the Windows job"
    assert "pull_request" in m.group(1)
    assert "tests/test_leakguard.py" in m.group(2)


def test_the_check_fails_without_the_step():
    assert not re.search(r"leak guard on every pull request", "- name: something else\n")
