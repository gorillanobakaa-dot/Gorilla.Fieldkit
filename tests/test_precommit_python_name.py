"""The commit check asks for the real python.exe first on Windows, where `python3` is a starter that starts it: two
programs for each of its four Python starts (2026-12-30, 106 such pairs in 15 minutes on the owner's laptop)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "pre-commit"
SH = shutil.which("sh")


def _chosen(tmp_path, system, with_pytest=("python", "python3")):
    """Run the hook's own lines that choose the interpreter, with two pretended programs on PATH. -> the name chosen."""
    text = HOOK.read_text(encoding="utf-8")
    part = text[text.index('NAMES="python3 python"'):text.index('if [ -z "$PY" ]')]
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("python", "python3"):
        f = folder / name
        f.write_text(f"#!/bin/sh\nexit {0 if name in with_pytest else 1}\n", encoding="utf-8", newline="\n")
        f.chmod(0o755)
    script = tmp_path / "part.sh"
    script.write_text('PATH="$PWD/bin:$PATH"\nPY=""\nMAIN_VENV=""\n' + part + 'echo "$PY"\n', encoding="utf-8", newline="\n")
    env = {**{k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "OS")}, **({"OS": system} if system else {})}
    return subprocess.run([SH, "part.sh"], cwd=tmp_path, env=env, capture_output=True, text=True).stdout.strip()


@pytest.mark.skipif(not SH, reason="no sh on this computer: git runs its hooks with one")
@pytest.mark.parametrize("system,with_pytest,want", [
    ("Windows_NT", ("python", "python3"), "python"),
    ("", ("python", "python3"), "python3"),
    ("Windows_NT", ("python3",), "python3"),
    ("", ("python",), "python"),
])
def test_the_real_program_is_asked_first_and_still_checked_for_pytest(tmp_path, system, with_pytest, want):
    assert _chosen(tmp_path, system, with_pytest) == want
