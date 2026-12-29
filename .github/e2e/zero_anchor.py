"""e2e: the real `fieldkit zero anchor`, its hook and `rotate check` on this OS, in temporary folders. The Zero seat
holder gets COMPACT (exit 1) and its anchor back; another session over the same line gets ROTATE (exit 2)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ZERO, OTHER = "1a57e34b-0000-4000-8000-000000000001", "5e56daf3-0000-4000-8000-000000000002"


def run(args, env, stdin=None):
    r = subprocess.run([sys.executable, "-m", *args], capture_output=True, text=True, timeout=300, input=stdin,
                       encoding="utf-8", errors="replace", env=env)
    print(args, r.returncode, r.stdout[-2000:], r.stderr[-2000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(root / "claude"), FIELDKIT_ZERO_DIR=str(root / "zero"),
               FIELDKIT_COORDINATION_DIR=str(root / "coord"), FIELDKIT_ROTATE_DIR=str(root / "rotate"))
    (root / "coord").mkdir()
    (root / "coord" / "NET.yaml").write_text(
        f"epoch: 1\nnet: open\nzero:\n  station: claude:{ZERO[:8]}@{socket.gethostname()}\n", encoding="utf-8")
    projects = root / "claude" / "projects" / "p"
    projects.mkdir(parents=True)
    for sid in (ZERO, OTHER):
        call = {"type": "assistant", "timestamp": "2026-12-10T00:00:00Z", "entrypoint": "claude-desktop",
                "message": {"id": "m1", "model": "unpriced", "content": [], "usage": {
                    "input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 400_000,
                    "output_tokens": 1}}}
        (projects / f"{sid}.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
    env["DISABLE_AUTO_COMPACT"] = "1"                 # without compaction the other session must ROTATE
    code, out = run(["fieldkit", "rotate", "check", "--session", ZERO], env)
    assert code == 1 and out.startswith("COMPACT") and "0 ROTATE" in out and "handover" not in out, out
    code, out = run(["fieldkit", "rotate", "check", "--session", OTHER], env)
    assert code == 2 and "ROTATE" in out, out

    code, _ = run(["fieldkit", "zero", "anchor", "job", "test-job", "--branch", "g/x"], env)
    assert code == 0
    sitrep = root / "sitrep.md"
    sitrep.write_text("nothing about it\n", encoding="utf-8")
    assert run(["fieldkit", "zero", "anchor", "check", "--sitrep", str(sitrep)], env)[0] == 3
    sitrep.write_text("g/x is in CI\n", encoding="utf-8")
    assert run(["fieldkit", "zero", "anchor", "check", "--sitrep", str(sitrep)], env)[0] == 0

    for event in ("PreCompact", "SessionStart"):
        call = json.dumps({"hook_event_name": event, "session_id": ZERO})
        assert "test-job" in run(["fieldkit.zero.anchor", "--hook"], env, stdin=call)[1]
        call = json.dumps({"hook_event_name": event, "session_id": OTHER})
        assert run(["fieldkit.zero.anchor", "--hook"], env, stdin=call)[1] == ""
print("e2e zero-anchor: PASS")
