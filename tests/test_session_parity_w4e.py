"""G17.29 wave 4, group 4: rotate caller, start-text, next-step, done-line, agent-rule, can-compact, note-drop,
coordination-dir in gorilla-audit answer the same as the old Python in fieldkit/tokens/rotate.py. No owner data."""
import copy
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4e", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "agent-rule" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-4 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate  # noqa: E402

def ga(*args, stdin=None, env=None):
    e = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID", "CODEX_THREAD_ID",
                                                           "CODEX_SESSION_ID", "DISABLE_AUTO_COMPACT", "DISABLE_COMPACT", "FIELDKIT_COORDINATION_DIR")}
    e.update(env or {})
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin, env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")

ROWS = [
    {"source": "claude-code", "entrypoint": "cli", "cwd": "/w/x", "level": "ROTATE", "why": ["a", "b"], "context_last": 152500, "path": "/p/t.jsonl"},
    {"source": "claude-code", "entrypoint": "claude-desktop", "cwd": "", "level": "ROTATE", "why": ["a"], "context_last": 500, "path": "/p/t.jsonl"},
    {"source": "claude", "entrypoint": "claude-desktop-x", "level": "WARN", "why": [], "context_last": 1500, "path": "/p"},
    {"source": "antigravity", "entrypoint": "", "cwd": "/c", "level": "ROTATE", "why": ["z"], "context_last": 2500, "path": "/p"},
    {"source": "antigravity", "entrypoint": "cli", "level": "ROTATE", "why": ["z"], "context_last": 0, "path": "/p"},
    {"source": "codex", "entrypoint": "", "level": "ROTATE", "why": ["q"], "context_last": 3000, "path": "/p"},
    {"source": "gemini", "entrypoint": "", "level": "ROTATE", "why": ["q"], "context_last": 3000, "path": "/p"},
    {"source": "weird", "entrypoint": "", "level": "ROTATE", "why": ["q"], "context_last": 3000, "path": "/p"},
    {"source": "", "entrypoint": "claude-desktop", "level": "ROTATE", "why": ["q"], "context_last": 4500, "path": "/p"},
    {"source": "kiro", "entrypoint": "", "level": "WARN", "why": ["q"], "context_last": 4500, "path": "/p"},
]

def test_texts_are_the_same():
    for row in ROWS:
        for owner in (False, True):
            flags = ["--owner"] if owner else []
            s = json.dumps(row)
            assert ga("start-text", *flags, stdin=s) == (0, rotate.start_text(row, owner)), (row, owner)
            assert ga("done-line", *flags, stdin=s) == (0, rotate.rotation_done_line(row, owner)), (row, owner)
            assert ga("next-step", *flags, stdin=s) == (0, rotate.next_step(row, None, owner)), (row, owner)
            assert ga("next-step", "--transcript", "/t/x.jsonl", *flags, stdin=s) == (0, rotate.next_step(row, "/t/x.jsonl", owner))

def test_agent_rule_is_the_same():
    for src in ["claude-code", "Antigravity", "codex", "kiro", "nobody", ""]:
        for key in ["rotate_at", "window", "windows", "compacts", "successor_model", "nokey", "evidence", "rotate_at_why"]:
            want = rotate.agent_rule(src, key)
            code, out = ga("agent-rule", src, key)
            assert (code == 3 and out == "none") if want is None else (code == 0 and json.loads(out) == want), (src, key, out, want)

def test_can_compact_is_the_same(monkeypatch):
    for env in [{}, {"DISABLE_AUTO_COMPACT": "1"}, {"DISABLE_COMPACT": "false"}, {"DISABLE_COMPACT": " Yes "}, {"DISABLE_AUTO_COMPACT": "0"}]:
        for row in ROWS:
            want = rotate.can_compact(row, env=env)
            code, out = ga("can-compact", stdin=json.dumps(row), env=env)
            assert (out == "yes") is want and code == (0 if want else 3), (row, env)

def test_caller_is_the_same():
    for env in [{}, {"CLAUDE_CODE_SESSION_ID": "s1"}, {"CODEX_SESSION_ID": "c2"}, {"CODEX_THREAD_ID": "t", "CODEX_SESSION_ID": "c"},
                {"CLAUDE_CODE_SESSION_ID": "s", "CODEX_THREAD_ID": "t"}, {"ANTIGRAVITY_CONVERSATION_ID": "a"}]:
        want = rotate.caller(env)
        code, out = ga("caller", env=env)
        assert (code, out) == ((3, "none") if want is None else (0, f"{want[0]} {want[1]}")), env

def test_note_drop_is_the_same():
    metas = [{"context_last": 100000, "compactions": 0, "compact_at": 0}, {"context_last": 100000, "compactions": 1, "compact_at": 90000, "drop_from": 100000},
             {"context_last": 10000, "compactions": 0, "compact_at": 0}, {"context_last": 100000, "compactions": 0, "compact_at": 0, "drop_from": 0}]
    for m in metas:
        for ctx in [10, 64999, 65000, 65001, 100000, 4_000_000]:
            want = copy.deepcopy(m)
            rotate._note_drop(want, ctx)
            code, out = ga("note-drop", ctx, stdin=json.dumps(m))
            assert code == 0 and json.loads(out) == want, (m, ctx)

def test_coordination_dir_is_the_same(tmp_path, monkeypatch):
    main = tmp_path / "main"
    (main / "fieldkit").mkdir(parents=True)
    (main / ".git" / "worktrees" / "w").mkdir(parents=True)
    (main / ".git" / "worktrees" / "w" / "commondir").write_text("../..\n", encoding="utf-8")
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'w'}\n", encoding="utf-8")
    plain = tmp_path / "plain"
    plain.mkdir()
    odd = tmp_path / "odd"
    odd.mkdir()
    (odd / ".git").write_text("nonsense\n", encoding="utf-8")
    for root in (main, wt, plain, odd):
        monkeypatch.setattr(rotate, "_root", lambda r=root: r)
        monkeypatch.delenv("FIELDKIT_COORDINATION_DIR", raising=False)
        code, out = ga("coordination-dir", root)
        assert code == 0 and Path(out) == rotate.coordination_dir(), root
    code, out = ga("coordination-dir", plain, env={"FIELDKIT_COORDINATION_DIR": str(tmp_path / "z")})
    assert Path(out) == tmp_path / "z"
