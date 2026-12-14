"""The real command, on this system: a person's turn is announced, a headless job is silent, doctor's swap works."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, FIELDKIT_VOICE_HOME=str(tmp), HOME=str(tmp), USERPROFILE=str(tmp))
(tmp / "voice.yaml").write_text("batch_seconds: 0\n", encoding="utf-8")


def hook(entrypoint):
    t = tmp / f"{entrypoint}.jsonl"
    t.write_text(json.dumps({"type": "user", "turnOrigin": "human", "entrypoint": entrypoint,
                             "message": {"content": "go"}}) + "\n", encoding="utf-8")
    payload = {"session_id": "s", "transcript_path": str(t), "cwd": "/x/demo", "hook_event_name": "Stop"}
    r = subprocess.run([sys.executable, "-m", "fieldkit", "voice", "hook", "--event", "stop"], env=env,
                       input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout == "", (r.returncode, r.stdout, r.stderr)
    return (tmp / "voice.log").read_text(encoding="utf-8").splitlines()[-1]


assert "silent (stop): headless" in hook("sdk-cli")
assert "queued (stop): done demo" in hook("cli")
settings = tmp / ".claude" / "settings.json"
settings.parent.mkdir()
settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}))
subprocess.run([sys.executable, "-c", "from fieldkit.voice import hook; hook.install()"], env=env, check=True)
got = settings.read_text(encoding="utf-8")
assert "voice hook --event stop" in got and "say done" not in got, got
print("voice hook: ok")
