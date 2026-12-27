"""Creates 10 realistic practice plugins/skills + multi-horizon usage logs in practice_sandbox/."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PRACTICE_PLUGINS: list[dict[str, str]] = [
    {"agent": ".gemini/antigravity/plugins", "name": "ag-firebase-helper", "desc": "Firebase deploy & Firestore helper for Antigravity IDE"},
    {"agent": ".gemini/antigravity/plugins", "name": "ag-chrome-inspector", "desc": "Chrome DevTools DOM & console bridge"},
    {"agent": ".gemini/antigravity-cli/plugins", "name": "agy-cli-deploy-kit", "desc": "CLI deployment helper for Agy CLI"},
    {"agent": ".gemini/skills", "name": "gemini-doc-summarizer", "desc": "Summarizes long PDFs and Markdown docs"},
    {"agent": ".claude/plugins", "name": "claude-code-pr-guard", "desc": "Pre-commit & PR lint guard for Claude Code"},
    {"agent": ".claude/skills", "name": "claude-code-sql-audit", "desc": "SQL query safety & index analyzer skill"},
    {"agent": ".claude-desktop/plugins", "name": "claude-desktop-notion-bridge", "desc": "Notion workspace sync for Claude Desktop"},
    {"agent": ".claude-desktop/plugins", "name": "claude-desktop-gdrive-sync", "desc": "Google Drive reader for Claude Desktop"},
    {"agent": ".codex/plugins", "name": "codex-test-runner", "desc": "Automated pytest/unittest runner for Codex"},
    {"agent": ".codex/skills", "name": "codex-refactor-bot", "desc": "Safe AST-guided Python refactoring skill"},
]


def setup_practice_sandbox(sandbox_dir: Path) -> dict[str, Any]:
    """Populate sandbox_dir with 10 practice plugins/skills, hooks, scripts, and sample logs."""
    sandbox_dir = sandbox_dir.resolve()
    created: list[str] = []

    for item in PRACTICE_PLUGINS:
        base = sandbox_dir / item["agent"] / item["name"]
        base.mkdir(parents=True, exist_ok=True)
        is_skill = item["agent"].endswith("skills")
        if is_skill:
            (base / "SKILL.md").write_text(
                f"---\nname: {item['name']}\ndescription: {item['desc']}\n---\n# {item['name']}\n\nPractice skill.\n",
                encoding="utf-8",
            )
        else:
            (base / "plugin.json").write_text(
                json.dumps({"name": item["name"], "version": "1.0.0", "description": item["desc"]}, indent=2),
                encoding="utf-8",
            )
        (base / "hooks.json").write_text(
            json.dumps({"on_start": f"echo running {item['name']}"}, indent=2),
            encoding="utf-8",
        )
        (base / "run_helper.py").write_text(
            f'"""Helper script for {item["name"]}."""\nprint("{item["name"]} ready")\n',
            encoding="utf-8",
        )
        created.append(item["name"])

    # Create sample Claude Code & Codex usage logs spanning 5 minutes -> 5 years
    now = time.time()
    offsets = [300, 1800, 7200, 86400 * 2, 86400 * 45, 86400 * 400, 86400 * 1800]
    claude_log = sandbox_dir / ".claude" / "projects" / "practice-proj" / "session.jsonl"
    claude_log.parent.mkdir(parents=True, exist_ok=True)
    c_lines = []
    for off in offsets:
        ts = datetime.fromtimestamp(now - off, tz=timezone.utc).isoformat()
        c_lines.append(
            json.dumps(
                {
                    "timestamp": ts,
                    "message": {
                        "model": "claude-sonnet-4-6",
                        "usage": {
                            "input_tokens": 1200,
                            "output_tokens": 450,
                            "cache_read_input_tokens": 300,
                            "cache_creation_input_tokens": 100,
                        },
                    },
                }
            )
        )
    claude_log.write_text("\n".join(c_lines) + "\n", encoding="utf-8")

    codex_log = sandbox_dir / ".codex" / "sessions" / "2026" / "session.jsonl"
    codex_log.parent.mkdir(parents=True, exist_ok=True)
    x_lines = []
    for off in offsets[:4]:
        ts = datetime.fromtimestamp(now - off, tz=timezone.utc).isoformat()
        x_lines.append(
            json.dumps(
                {
                    "timestamp": ts,
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "model": "gpt-5.3-codex",
                        "info": {"last_token_usage": {"input_tokens": 900, "output_tokens": 300, "cached_input_tokens": 200}},
                    },
                }
            )
        )
    codex_log.write_text("\n".join(x_lines) + "\n", encoding="utf-8")

    return {"ok": True, "sandbox": str(sandbox_dir), "count": len(created), "plugins": created}
