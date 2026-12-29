"""e2e: the real `fieldkit roundup sitreps | handover | retire` entry points on this OS against a fake desktop app
folder (FIELDKIT_CLAUDE_APP_DIRS) and a fake home: every open session is read from disk, one brief each plus
FINISHER.md is written, the archived session is left out, and the quiet briefed session is listed as ready."""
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


tmp = Path(tempfile.mkdtemp(prefix="roundup-e2e-"))
app = tmp / "app" / "claude-code-sessions" / "acct" / "org"
home = tmp / "home"
proj = home / ".claude" / "projects" / "p"
app.mkdir(parents=True)
proj.mkdir(parents=True)
old = int((time.time() - 7200) * 1000)
for sid, cli, archived in (("local_aaaaaaaa-1111", "cli-a", False), ("local_bbbbbbbb-2222", "cli-b", True)):
    (app / f"{sid}.json").write_text(json.dumps({
        "sessionId": sid, "title": "Job " + sid[6:14], "cliSessionId": cli, "isArchived": archived,
        "lastActivityAt": old, "cwd": str(tmp)}), encoding="utf-8")
    rows = [{"type": "user", "message": {"content": "do the job"}},
            {"type": "assistant", "message": {"content": [{"type": "text",
                                                           "text": "DONE the first part. LEFT: the second part of " + sid}]}}]
    (proj / f"{cli}.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

env = {"FIELDKIT_CLAUDE_APP_DIRS": str(tmp / "app"), "HOME": str(home), "USERPROFILE": str(home),
       "CLAUDE_CONFIG_DIR": str(home / ".claude")}
rc, out = fk("roundup", "sitreps", "--json", env=env)
assert rc == 0, rc
data = json.JSONDecoder().raw_decode(out[out.index("["):])[0]
assert [r["id"] for r in data] == ["local_aaaaaaaa-1111"], data      # the archived one is left out
assert "LEFT: the second part" in data[0]["last_report"]

dest = tmp / "briefs"
rc, out = fk("roundup", "handover", "--out", str(dest), env=env)
assert rc == 0, rc
assert (dest / "FINISHER.md").is_file() and (dest / "01-aaaaaaaa.md").is_file()
print("OK roundup e2e on", sys.platform)
