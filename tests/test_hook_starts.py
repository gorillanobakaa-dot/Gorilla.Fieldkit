"""G19.519 step 4: an ordinary commit starts at most MAX_STARTS Python programs in the commit hook.

Every interpreter start the hook makes goes through a wrapper that writes one line to a log before it runs the real
Python. The test fails above the written number, and it first proves the counter saw at least one start, so a broken
wrapper cannot pass by counting nothing."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "pre-commit"
SH = shutil.which("sh")
# Written number (row G19.519, Done when: below ten). Measured on the L15 for the seven gates of one commit: 4.0 s as
# two programs; the ceiling is the row's own number, lowered only by a measurement written into the row.
MAX_STARTS = 10


def _counting_python(tmp_path, log):
    d = tmp_path / "bin"
    d.mkdir(exist_ok=True)
    for name in ("python", "python3"):
        w = d / name
        w.write_text(f'#!/bin/sh\necho start >> "{log}"\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        w.chmod(0o755)
    return d


@pytest.mark.skipif(not SH, reason="no sh")
def test_an_ordinary_commit_starts_at_most_max_starts_python_programs(tmp_path):
    log = tmp_path / "starts.log"
    r = tmp_path / "repo"
    (r / "hooks").mkdir(parents=True)
    (r / "tests").mkdir()
    shutil.copy(HOOK, r / "hooks" / "pre-commit")
    (r / "tests" / "test_x.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    # PYTEST_*, FIELDKIT_*: the outer CI run's variables must not reach the hook's own checks (same as test_hook_reproduce)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTEST_", "FIELDKIT_"))}
    env["PATH"] = f"{_counting_python(tmp_path, log.as_posix())}:{env.get('PATH', '')}"
    env.pop("VIRTUAL_ENV", None)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["FIELDKIT_ADMISSION_HOME"] = str(tmp_path / "admission")
    subprocess.run(["git", "init", "-q", str(r)], check=True, env=env)
    subprocess.run(["git", "-C", str(r), "add", "-A"], check=True, env=env)
    p = subprocess.run([SH, "hooks/pre-commit"], cwd=r, capture_output=True, text=True, env=env, timeout=300)
    assert p.returncode == 0, p.stdout + p.stderr
    starts = log.read_text(encoding="utf-8").count("start") if log.exists() else 0
    assert starts > 0, "the counting wrapper saw no start: the hook did not use the wrapper"
    assert starts <= MAX_STARTS, f"{starts} Python programs started by one ordinary commit (ceiling {MAX_STARTS})"
