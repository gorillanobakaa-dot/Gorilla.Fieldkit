"""The real commands, on this system: a fresh install wires every agent, an update swaps the faulty hooks, a headless
run is silent, a person's turn is announced with the session's title, and Gorilla OpenCode's variables are read."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import mkdtemp

from fieldkit.voice import hook as vh

BARE = "powershell -c 'Add-Type -AssemblyName System.Speech; done'" if sys.platform == "win32" else "say done"


def world():
    tmp = Path(mkdtemp())
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "GEMINI", "KIRO", "XDG"))}
    env.update(FIELDKIT_VOICE_HOME=str(tmp / "voice"), HOME=str(tmp), USERPROFILE=str(tmp),
               FIELDKIT_CLAUDE_APP_DIRS=str(tmp / "app"))
    (tmp / "voice").mkdir()
    (tmp / "voice" / "voice.yaml").write_text("batch_seconds: 0\n", encoding="utf-8")
    return tmp, env


def fk(env, *args, stdin=""):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "voice", *args], env=env, input=stdin,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, (args, r.returncode, r.stdout, r.stderr)
    return r.stdout


def last(tmp):
    return (tmp / "voice" / "voice.log").read_text(encoding="utf-8").splitlines()[-1]


# -- a fresh install: every agent on the computer gets its own hook -------------------------------------------------
data = vh.data()
tmp, env = world()
for w in data["wiring"].values():
    (tmp / w["dir"]).mkdir(parents=True, exist_ok=True)
fk(env, "wire", "--add")
for agent, w in data["wiring"].items():
    got = (tmp / w["dir"] / w["file"]).read_text(encoding="utf-8")
    assert "voice hook --event stop" in got, (agent, got)
assert fk(env, "wire", "--add") == "", "a second install changes nothing"

# -- an update from the faulty hooks: bare speech goes, the user's own hooks stay, nothing new appears --------------
tmp, env = world()
claude = tmp / ".claude" / "settings.json"
claude.parent.mkdir()
claude.write_text(json.dumps({"model": "x", "hooks": {
    "Stop": [{"hooks": [{"type": "command", "command": BARE}]}, {"hooks": [{"type": "command", "command": "mine"}]}],
    "Notification": [{"hooks": [{"type": "command", "command": BARE}]}]}}), encoding="utf-8")
(tmp / ".codex").mkdir()
fk(env, "wire")
got = claude.read_text(encoding="utf-8")
assert "voice hook --event stop" in got and "mine" in got and '"model": "x"' in got and "done" not in got, got
assert not (tmp / ".codex" / "hooks.json").exists(), "an update adds nothing where there was no speech hook"


# -- silent for a headless session, speaks the title for a person ---------------------------------------------------
def claude_stop(entrypoint):
    t = tmp / f"{entrypoint}.jsonl"
    t.write_text(json.dumps({"type": "user", "turnOrigin": "human", "entrypoint": entrypoint,
                             "message": {"content": "go"}}) + "\n", encoding="utf-8")
    payload = {"session_id": "c1", "transcript_path": str(t), "cwd": "/x/demo", "hook_event_name": "Stop"}
    assert fk(env, "hook", "--event", "stop", stdin=json.dumps(payload)) == ""


claude_stop("sdk-cli")
assert "silent (stop): headless" in last(tmp), last(tmp)
store = tmp / "app" / "claude-code-sessions" / "a" / "o"
store.mkdir(parents=True)
(store / "local_1.json").write_text(json.dumps({"sessionId": "local_1", "cliSessionId": "c1", "title": "Zero"}),
                                    encoding="utf-8")
claude_stop("claude-desktop")
assert "queued (stop): done Zero" in last(tmp), last(tmp)

# -- Gorilla OpenCode hands the facts over in variables -------------------------------------------------------------
oc = dict(env, GORILLA_HOOK_SESSION="s1", GORILLA_HOOK_FINISH_REASON="canceled")
fk(oc, "hook", "--event", "stop", "--agent", "opencode")
assert "did not finish" in last(tmp), last(tmp)
print("voice hook: ok")
