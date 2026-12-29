"""e2e: the real `fieldkit zero chain` and `zero escalate` on this OS, on a net in temporary folders."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def run(args, env):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "zero", *args], capture_output=True, text=True,
                       timeout=300, encoding="utf-8", errors="replace", env=env)
    print(args, r.returncode, r.stdout[-2000:], r.stderr[-2000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(root / "claude"), FIELDKIT_ZERO_DIR=str(root / "zero"),
               FIELDKIT_COORDINATION_DIR=str(root / "coord"))
    env.pop("CLAUDE_CODE_SESSION_ID", None)
    env.pop("CLAUDECODE", None)
    (root / "coord").mkdir()
    code, _ = run(["open", "--as", "claude:boss"], env)
    assert code == 0
    code, out = run(["chain", "--as", "claude:hand", "--json"], env)
    above = [row["level"] for row in json.loads(out)["above"]]
    assert code == 0 and above[-1] == "owner" and "site_zero" in above, above
    code, out = run(["escalate", "which file?", "--as", "claude:hand"], env)
    assert code == 0 and "site zero" in out, out
    code, out = run(["escalate", "which colour?", "--as", "claude:boss"], env)
    assert code == 0 and "top of the chain" in out, out
print("e2e zero-chain: PASS")
