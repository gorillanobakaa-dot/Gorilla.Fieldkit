"""e2e (owner order 2026-12-11): fieldkit override on this OS, through the real entry points. A broken workflow gate is
passed once with a reason (Claude Code hook and the OpenCode/Kiro shell hook), the use is a ledger row and a repair,
the pass is spent after one call, and a hard line is never passed."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(args, env, stdin=""):
    r = subprocess.run([sys.executable, *args], input=stdin, capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace", cwd=ROOT, env=env)
    print(r.stdout[-2000:], r.stderr[-2000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r


# a background child of the hook may still write in home while the folder is removed (main red, 2026-12-20)
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    home = Path(d) / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), PYTHONPATH=str(ROOT),
               FIELDKIT_OVERRIDES_DIR=str(home / "ov"), FIELDKIT_REFUSALS_DIR=str(home / "ref"),
               FIELDKIT_AUTOPILOT_STATE=str(home / "ap"), CLAUDE_CODE_SESSION_ID="e2e-session")
    grep = json.dumps({"tool_name": "Grep", "tool_input": {"pattern": "x", "path": "/"}, "session_id": "e2e-session"})
    hook = ["-m", "fieldkit.autopilot.toolrouter", "--hook"]
    assert '"deny"' in run(hook, env, grep).stdout                                  # the gate refuses
    r = run(["-m", "fieldkit", "override", "search-route", "--why", "e2e: the search gate is wrong here"], env)
    assert r.returncode == 0 and "PASS" in r.stdout, r.stdout
    assert '"deny"' not in run(hook, env, grep).stdout                              # one pass, one call
    assert '"deny"' in run(hook, env, grep).stdout                                  # spent
    shell = ["-m", "fieldkit.autopilot.shell_hook", "--command", "find / -name foo"]
    assert run(shell, env).returncode == 2
    run(["-m", "fieldkit", "override", "tool-router", "--why", "e2e: the router is wrong here today"], env)
    assert run(shell, env).returncode == 0
    r = run(["-m", "fieldkit", "override", "secrets-read", "--why", "e2e: a hard line must never pass"], env)
    assert r.returncode == 1 and "HARD LINE" in r.stdout, r.stdout
    rows = (home / "ov" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
    assert {json.loads(x)["gate"] for x in rows} == {"search-route", "tool-router"}, rows
    r = run(["-m", "fieldkit", "override", "report", "--json"], env)
    assert json.loads(r.stdout)["open"] == 2
    r = run(["-m", "fieldkit.aliases", "override", "archive-gate", "--show"], env)
    assert r.returncode == 0 and "fieldkit override archive-gate" in r.stdout, r.stdout
print("E2E OK: override on", sys.platform)
