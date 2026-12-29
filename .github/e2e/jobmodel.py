"""e2e (P78): jobmodel on a real runner, from the installed package: nothing said starts the cheap normal row, hard
starts Opus, extreme without the owner's allow is refused (exit 3) and names the cheaper model. Linux and Windows.
The two model names are read from the table the tool reads (fieldkit/lifecycle/profiles.yaml): 2026-12-23 the owner
moved the table to a new Opus, this script still named the old one, and main was red after a batch of 17."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

TABLE = Path(__file__).resolve().parents[2] / "fieldkit/lifecycle/profiles.yaml"
ROLES = yaml.safe_load(TABLE.read_text(encoding="utf-8"))["agents"]["claude"]["roles"]
assert ROLES["executor"].startswith("claude-sonnet-") and ROLES["orchestrator"].startswith("claude-opus-"), ROLES
root = Path(tempfile.mkdtemp())
env = dict(os.environ, FIELDKIT_MODEL_PROFILE=str(root / "active.json"), FIELDKIT_MODEL_EXCEPTIONS=str(root / "ex.json"))
for k in ("FIELDKIT_AUTOPILOT", "FIELDKIT_JOB_DIR"):
    env.pop(k, None)


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "models", "jobmodel", *args], capture_output=True, text=True,
                       env=env, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


rc, out = fk("--json")
assert rc == 0 and json.loads(out)["model"] == ROLES["executor"], out
# G19.168: the table's pick must also be allowed to a worker (the owner's grant here); else the allowed sibling or Sonnet
(root / "ex.json").write_text(json.dumps({ROLES["orchestrator"].replace("claude-", ""): {"by": "owner-at-terminal", "why": "e2e", "model": ROLES["orchestrator"],
    "at_epoch": 0, "until_epoch": 4102444800, "until": "2100-01-01 00:00:00"}}), encoding="utf-8")
rc, out = fk("--difficulty", "hard", "--json")
assert rc == 0 and json.loads(out)["model"] == ROLES["orchestrator"], out
rc, out = fk("--difficulty", "extreme", "--json")
d = json.loads(out)
assert rc == 3 and d["refused"] and d["model"] != "claude-fable-5-2", out
print("PASS jobmodel: normal, hard, extreme refused on", sys.platform)
