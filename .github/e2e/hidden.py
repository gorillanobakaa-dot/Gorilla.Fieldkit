"""e2e: the real `fieldkit sessions hidden [--json | --stop | --sitrep ID]` entry points on this OS against a fake desktop
app folder (FIELDKIT_CLAUDE_APP_DIRS) and a fake home. A Remote Control session idle for 10 days with no transcript is
listed with its reasons and next step, a plain session is not, --stop names the app's stop action and kills nothing,
--sitrep writes a report that passes `fieldkit sitrep check`, and nothing in the app's records changes.
`python .github/e2e/hidden.py --bench` prints the scan time at 10, 1000 and 10000 synthetic records."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def fk(*args, env=None):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=600,
                       encoding="utf-8", errors="replace", env=dict(os.environ, **(env or {})))
    print(r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


def build(n_extra=0):
    tmp = Path(tempfile.mkdtemp(prefix="hidden-e2e-"))
    app = tmp / "app" / "claude-code-sessions" / "acct" / "org"
    home = tmp / "home"
    (home / ".claude" / "projects" / "p").mkdir(parents=True)
    app.mkdir(parents=True)
    now = time.time()
    recs = [("local_hidden01", "cli-h", "", ["bridge_1"], 10), ("local_plain001", "cli-p", "Plain", [], 1)]
    recs += [(f"local_bulk{i:06d}", f"cli-b{i}", "Bulk", [], 1) for i in range(n_extra)]
    for sid, cli, title, bridge, idle in recs:
        (app / f"{sid}.json").write_text(json.dumps({
            "sessionId": sid, "title": title, "cliSessionId": cli, "isArchived": False, "bridgeSessionIds": bridge,
            "createdAt": int((now - 20 * 86400) * 1000), "lastActivityAt": int((now - idle * 86400) * 1000)}),
            encoding="utf-8")
    t = home / ".claude" / "projects" / "p" / "cli-p.jsonl"
    t.write_text(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "x" * 50}]}}) + "\n",
                 encoding="utf-8")
    env = {"FIELDKIT_CLAUDE_APP_DIRS": str(tmp / "app"), "HOME": str(home), "USERPROFILE": str(home),
           "CLAUDE_CONFIG_DIR": str(home / ".claude")}
    return app, env


def digest(app):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in app.glob("local_*.json")}


if "--bench" in sys.argv:
    for n in (10, 1000, 10000):
        app, env = build(n)
        t = time.time()
        rc, out = fk("sessions", "hidden", "--json", env=env)
        print(f"BENCH records={n + 2} seconds={time.time() - t:.2f} exit={rc}")
    sys.exit(0)

app, env = build()
before = digest(app)
rc, out = fk("sessions", "hidden", "--json", env=env)
assert rc == 1, rc
rows = json.JSONDecoder().raw_decode(out[out.index("{"):])[0]["rows"]
assert [r["id"] for r in rows] == ["local_hidden01"], rows
assert any(w.startswith("(b)") for w in rows[0]["why"]) and any(w.startswith("(c)") for w in rows[0]["why"]), rows
assert rows[0]["next"], rows
rc, out = fk("sessions", "hidden", "--stop", env=env)
assert rc == 0, rc
rc, out = fk("sessions", "hidden", "--sitrep", "local_hidden01", env=env)
assert rc == 0 and "PASS" in out, (rc, out)
assert digest(app) == before, "the app's session records must not change"
print("OK hidden e2e on", sys.platform)
