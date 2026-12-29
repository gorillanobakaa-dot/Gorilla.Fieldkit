"""End to end: the real command refuses a cold Opus wake, retires it, and shows that no cap is set."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, HOME=str(tmp), USERPROFILE=str(tmp), CLAUDE_CONFIG_DIR=str(tmp / "claude"),
           FIELDKIT_COSTGUARD_HOME=str(tmp / "cg"))
t = tmp / "claude" / "projects" / "p" / "abcdef12-0000.jsonl"
t.parent.mkdir(parents=True)
t.write_text(json.dumps({"message": {"model": "claude-opus-5-5", "usage": {"input_tokens": 200000}}}) + "\n",
             encoding="utf-8")
os.utime(t, (time.time() - 7200,) * 2)


def run(*args, code):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "costguard", *args], env=env, capture_output=True, text=True)
    assert r.returncode == code, (args, r.returncode, r.stdout, r.stderr)
    return r.stdout


assert json.loads(run("estimate", "abcdef12", "--json", code=3))["tokens"] == 200000
run("retire", "abcdef12", "--left", "nothing", code=0)
assert "RETIRED" in run("estimate", "abcdef12", code=3)
assert json.loads(run("cap", "--json", code=0))["caps"]["daily_usd"] == 0
run("cap", "500", "5000", code=3)            # no terminal: an agent cannot raise its own cap
print("OK costguard end to end")
