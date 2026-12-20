"""e2e (P78): jobmodel on a real runner, from the installed package: nothing said starts the cheap normal row, hard
starts Opus, extreme without the owner's allow is refused (exit 3) and names the cheaper model. Linux and Windows."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(tempfile.mkdtemp())
env = dict(os.environ, FIELDKIT_MODEL_PROFILE=str(root / "active.json"), FIELDKIT_MODEL_EXCEPTIONS=str(root / "ex.json"))
for k in ("FIELDKIT_AUTOPILOT", "FIELDKIT_JOB_DIR"):
    env.pop(k, None)


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "models", "jobmodel", *args], capture_output=True, text=True,
                       env=env, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


rc, out = fk("--json")
assert rc == 0 and json.loads(out)["model"] == "claude-sonnet-5-5", out
rc, out = fk("--difficulty", "hard", "--json")
assert rc == 0 and json.loads(out)["model"] == "claude-opus-5-5", out
rc, out = fk("--difficulty", "extreme", "--json")
d = json.loads(out)
assert rc == 3 and d["refused"] and d["model"] != "claude-fable-5-2", out
print("PASS jobmodel: normal, hard, extreme refused on", sys.platform)
