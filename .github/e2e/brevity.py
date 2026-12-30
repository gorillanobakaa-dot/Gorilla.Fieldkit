"""e2e: the real `fieldkit brevity` entry point on this OS against a fake desktop app folder and home: SITREP reads a
session from disk, ENDEX proves a clean one and says ARCHIVE, HOLD sets the flag and RESUME lifts it."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def fk(*args, env=None):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace", env=dict(os.environ, **(env or {})))
    print(r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


tmp = Path(tempfile.mkdtemp(prefix="brevity-e2e-"))
app = tmp / "app" / "claude-code-sessions" / "acct" / "org"
home = tmp / "home"
proj = home / ".claude" / "projects" / "p"
app.mkdir(parents=True)
proj.mkdir(parents=True)
sid = "local_aaaaaaaa-1111"
(app / f"{sid}.json").write_text(json.dumps({
    "sessionId": sid, "title": "Job A", "cliSessionId": "cli-a", "isArchived": False,
    "lastActivityAt": int((time.time() - 7200) * 1000), "cwd": str(tmp)}), encoding="utf-8")
(proj / "cli-a.jsonl").write_text(json.dumps({"type": "assistant", "message": {"content": [
    {"type": "text", "text": "DONE the whole job, nothing is left to do."}]}}), encoding="utf-8")

env = {"FIELDKIT_CLAUDE_APP_DIRS": str(tmp / "app"), "HOME": str(home), "USERPROFILE": str(home),
       "CLAUDE_CONFIG_DIR": str(home / ".claude")}
rc, out = fk("brevity", "sitrep", sid, "--json", env=env)
assert rc == 0 and "whole job" in out and "NEXT" not in out.split("\n")[0], rc
rc, out = fk("brevity", "endex", sid, env=env)
assert rc == 0 and "ARCHIVE" in out and "NEXT:" in out, out
rc, out = fk("brevity", "hold", "e2e", env=env)
assert rc == 0 and "HOLD since" in out, out
rc, out = fk("brevity", "resume", env=env)
assert rc == 0 and "HOLD lifted" in out, out
print("OK brevity e2e on", sys.platform)
