"""e2e: the /goal cost warning through the real entry points, on this OS.

`fieldkit goal-cost` prints the warning for every agent; the hook, fed the call Claude Code really sends after /goal,
prints JSON that carries the warning to the model AND the person and never blocks; an ordinary prompt stays silent."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys
import uuid


def run(*args, stdin=None):
    p = subprocess.run([sys.executable, "-m", "fieldkit", *args], input=stdin, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    print(f"$ fieldkit {' '.join(args)} -> {p.returncode}\n{p.stdout}{p.stderr}")
    return p


def main():
    for agent in ("claude", "codex", "gemini", "antigravity", "opencode"):
        p = run("goal-cost", "--agent", agent, "--lang", "en")
        assert p.returncode == 0 and "Are you sure" in p.stdout and "$" in p.stdout, agent
    sid = "e2e-" + uuid.uuid4().hex
    call = {"hook_event_name": "UserPromptSubmit", "session_id": sid,
            "prompt": "A session-scoped Stop hook is now active with condition: finish"}
    p = run("goal-cost", "--hook", stdin=json.dumps(call))
    out = json.loads(p.stdout)
    assert out["systemMessage"] == out["hookSpecificOutput"]["additionalContext"] and "/goal off" in out["systemMessage"]
    assert "decision" not in out and "continue" not in out, "the warning must never block"
    p = run("goal-cost", "--hook", stdin=json.dumps({**call, "prompt": "hello"}))
    assert p.stdout.strip() == "", "an ordinary prompt must stay silent"
    print("goal-cost e2e: PASS")


if __name__ == "__main__":
    main()
