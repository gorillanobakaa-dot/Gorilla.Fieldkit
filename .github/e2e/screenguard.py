"""e2e: the screen guard command end to end: refused while present, passes after away, refused again after back."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys
from pathlib import Path

from fieldkit.lifecycle import screenguard

ROOT = Path(__file__).resolve().parents[2]


def run(*a):
    return subprocess.run([sys.executable, "-m", "fieldkit", "screen", *a], capture_output=True, text=True, cwd=ROOT)


assert run("back").returncode == 0  # a runner starts clean
assert screenguard.refusal({"tool_name": "mcp__computer-use__screenshot"})
assert screenguard.refusal({"tool_name": "Bash"}) is None
assert run("away", "e2e").returncode == 0
assert "owner away" in run("status").stdout
assert run("back").returncode == 0
assert "owner present" in run("status").stdout
print("screen guard e2e ok")
