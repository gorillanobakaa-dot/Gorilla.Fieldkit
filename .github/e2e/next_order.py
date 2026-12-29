"""e2e (G11.42): after a fresh install, the real Stop hooks give a worker its next order on this OS.

Claude Code's hook (`python -m fieldkit.tokens.rotate --stop-hook`) and Antigravity's adapter
(`fieldkit next-order --stop-hook --agent antigravity`) each answer a worker transcript with a NEXT ORDER that names a
row of a plan this script writes itself (2026-12-24: it asked for a row of the real plan, and turned red the day that
plan had no free row left); the row is leased (`fieldkit next-order leases`), given back (`release`), and an owner's own
chat is never held back. No GitHub call is needed: a failed open-PR read keeps nothing from working."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def run(args, stdin="", env=None):
    r = subprocess.run([sys.executable, *args], input=stdin, capture_output=True, text=True, timeout=600,
                       encoding="utf-8", errors="replace", env=dict(os.environ, **(env or {})))
    print(args, r.returncode, r.stdout[-2000:], r.stderr[-2000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


def transcript(root, sid, first):
    t = Path(root) / "projects" / "p" / f"{sid}.jsonl"
    t.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"type": "user", "timestamp": "2026-12-11T06:00:00Z", "cwd": os.getcwd(), "message": {"content": first}},
            {"type": "assistant", "timestamp": "2026-12-11T06:01:00Z", "cwd": os.getcwd(),
             "message": {"id": "m1", "model": "claude-sonnet-5-5", "stop_reason": "end_turn", "content": [],
                         "usage": {"input_tokens": 1, "output_tokens": 1}}}]
    t.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return t


def own_plan(root):
    """A project folder with four open rows: some stay free, so "never another row" below is a real check."""
    rows = Path(root) / "project" / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    for n in range(1, 5):
        (rows / f"G1.{n}.md").write_text(f"---\nstate: OPEN\nplan: docs/P53-ACTION-PLAN.md\n---\nPaint shed door {n}.\n", encoding="utf-8")
    return str(Path(root) / "project")


with tempfile.TemporaryDirectory() as d:
    plan = own_plan(d)
    env = {"FIELDKIT_NEXTORDER_HOME": str(Path(d) / "no"), "GH_TOKEN": "", "GITHUB_TOKEN": ""}
    sid = "e2ework-0000-1111"
    t = transcript(d, sid, "Background (from the session that started this one):\nwork the plan\nPLAN ROWS: pool")
    rc, out = run(["-m", "fieldkit.tokens.rotate", "--stop-hook"],
                  json.dumps({"transcript_path": str(t), "session_id": sid, "cwd": plan,
                              "stop_hook_active": False}), env)
    block = json.loads(out.strip().splitlines()[-1])
    assert block["decision"] == "block" and "NEXT ORDER" in block["reason"] and "plan row is G1.1" in block["reason"], block
    rc, out = run(["-m", "fieldkit", "next-order", "leases", "--json"], env=env)
    rows = json.loads(out)
    assert rc == 0 and len(rows) == 1 and rows[0]["live"] and rows[0]["session"] == sid, rows
    key = rows[0]["key"]
    assert run(["-m", "fieldkit", "next-order", "release", key, "--why", "e2e"], env=env)[0] == 0
    rc, out = run(["-m", "fieldkit", "next-order", "--stop-hook", "--agent", "antigravity"],
                  json.dumps({"conversationId": "agye2e-1", "transcriptPath": str(t), "cwd": plan}), env)
    assert json.loads(out)["decision"] == "continue", out
    for who, brief in ((sid, None), ("e2escoped-3333", "Background (from the session that started this one):\nfix one bug")):
        path = t if brief is None else transcript(d, who, brief)         # gave a row back / scoped: never another row
        rc, out = run(["-m", "fieldkit.tokens.rotate", "--stop-hook"],
                      json.dumps({"transcript_path": str(path), "session_id": who, "cwd": plan,
                                  "stop_hook_active": False}), env)
        assert "plan row" not in out, out
    owner = transcript(d, "ownerchat-2222", "hello, what does this repository do?")
    rc, out = run(["-m", "fieldkit.tokens.rotate", "--stop-hook"],
                  json.dumps({"transcript_path": str(owner), "session_id": "ownerchat-2222", "cwd": plan,
                              "stop_hook_active": False}), env)
    assert "NEXT ORDER" not in out, out
    rc, out = run(["-m", "fieldkit", "next-order", "free"], env=env)
    assert rc == 0
print("E2E OK: next-order on", sys.platform)
