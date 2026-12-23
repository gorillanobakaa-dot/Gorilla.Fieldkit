"""e2e (P78): jobmodel on a real runner, from the installed package: nothing said starts the cheap normal row, hard
starts Opus, extreme without the owner's allow is refused (exit 3) and names the cheaper model. Linux and Windows.
The model ids come from the installed profiles.yaml, so a model upgrade never turns this proof red."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from fieldkit.lifecycle import profiles

root = Path(tempfile.mkdtemp())
env = dict(os.environ, FIELDKIT_MODEL_PROFILE=str(root / "active.json"), FIELDKIT_MODEL_EXCEPTIONS=str(root / "ex.json"))
for k in ("FIELDKIT_AUTOPILOT", "FIELDKIT_JOB_DIR"):
    env.pop(k, None)


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "models", "jobmodel", *args], capture_output=True, text=True,
                       env=env, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


levels = profiles.load()["difficulty"]["levels"]
normal, hard, extreme = (levels[lv]["claude"]["executor"] for lv in ("normal", "hard", "extreme"))
assert len({normal, hard, extreme}) == 3, (normal, hard, extreme)
rc, out = fk("--json")
assert rc == 0 and json.loads(out)["model"] == normal, out
rc, out = fk("--difficulty", "hard", "--json")
assert rc == 0 and json.loads(out)["model"] == hard, out
rc, out = fk("--difficulty", "extreme", "--json")
d = json.loads(out)
assert rc == 3 and d["refused"] and d["model"] != extreme, out
print("PASS jobmodel: normal, hard, extreme refused on", sys.platform)
