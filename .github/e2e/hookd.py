"""e2e: the real switch, server and thin client. A refusal comes through the warm server, and still comes when the
server is gone."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
tmp = Path(tempfile.mkdtemp())
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
env = dict(os.environ, FIELDKIT_HOOKD_DIR=str(tmp / "hookd"), FIELDKIT_HOOKD_PORT=str(port), FIELDKIT_HOOKD_TRACE="1",
           FIELDKIT_HOOKD_NOSPAWN="1", FIELDKIT_ROOM_DIR=str(tmp / "room"), FIELDKIT_HOG_DIR=str(tmp / "hog"),
           FIELDKIT_REFUSALS_DIR=str(tmp / "refusals"), HOME=str(tmp), USERPROFILE=str(tmp))
settings = tmp / "settings.json"
settings.write_text(json.dumps({"hooks": {"PreToolUse": [{"hooks": [{"command":
                    f'"{sys.executable}" -m fieldkit.autopilot.toolrouter --hook'}]}]}}), encoding="utf-8")
subprocess.run([sys.executable, "-m", "fieldkit", "hookd", "on", "--settings", str(settings)], check=True, env=env, cwd=ROOT)
command = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
assert "client.py" in command, command
client = command.split('"')[3]
data = json.dumps({"session_id": "e2e", "cwd": str(ROOT), "hook_event_name": "PreToolUse", "tool_name": "Bash",
                   "tool_input": {"command": "git push origin main"}}).encode()  # a hard line: always refused


def call():
    r = subprocess.run([sys.executable, "-S", client, "fieldkit.autopilot.toolrouter", "--hook"], input=data,
                       capture_output=True, env=env, cwd=ROOT, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"], r.stderr.decode(errors="replace")


server = subprocess.Popen([sys.executable, "-m", "fieldkit.hookd.server"], env=env, cwd=ROOT)
try:
    for _ in range(150):   # G19.57: continue as soon as the port answers (up to 30 s), not after a fixed 5 s
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            assert server.poll() is None, "the server ended before it listened"
            time.sleep(0.2)
    else:
        raise AssertionError("the server did not listen within 30 s")
    for _ in range(40):    # a server that listens may still be loading: the client then answers cold, a refusal all the same
        verdict, trace = call()   # (2026-12-28, main red once: the first call 1.3 s after the start came back cold)
        assert verdict == "deny", (verdict, trace)
        if "hookd: warm" in trace:
            break
        time.sleep(0.5)
    assert "hookd: warm" in trace, (verdict, trace)
finally:
    server.kill()
    server.wait()
verdict, trace = call()
assert verdict == "deny" and "hookd: cold" in trace, (verdict, trace)
shutil.rmtree(tmp, ignore_errors=True)
print("PASS hookd: refused warm, refused cold")
