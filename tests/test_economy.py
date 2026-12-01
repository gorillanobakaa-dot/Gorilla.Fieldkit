"""Tests for fieldkit.economy (A1-A3: policy, check, apply)."""

import json
from pathlib import Path

from fieldkit.economy import core


def test_policy_loads():
    pol = core.load_policy()
    assert "agents" in pol
    for ag in ("antigravity", "agy", "codex", "gorilla-opencode", "opencode", "kiro", "claude"):
        assert ag in pol["agents"]


def test_check_and_apply_codex_toml(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('model = "gpt-6.2-astra"\nmodel_reasoning_effort = "medium"\n', encoding="utf-8")
    pol = {
        "agents": {
            "codex": {
                "config_paths": {"windows": str(cfg), "linux": str(cfg)},
                "allowed_models": ["gpt-6.2-astra"],
                "toml_settings": {"model_reasoning_effort": "low"},
            }
        }
    }
    res = core.check_agent("codex", policy=pol)
    assert any(r["rule"] == "toml.model_reasoning_effort" and r["status"] == "FAIL" for r in res)

    applied = core.apply_agent("codex", policy=pol, backup_root=tmp_path / "backups")
    assert applied["ok"] is True
    assert applied["status"] == "APPLIED"

    res2 = core.check_agent("codex", policy=pol)
    assert all(r["status"] == "PASS" for r in res2)


def test_apply_never_weakens_claude(tmp_path):
    cfg = tmp_path / "settings.json"
    cfg.write_text(json.dumps({"model": "sonnet"}), encoding="utf-8")
    pol = {
        "agents": {
            "claude": {
                "read_only": True,
                "config_paths": {"windows": str(cfg), "linux": str(cfg)},
            }
        }
    }
    res = core.apply_agent("claude", policy=pol, backup_root=tmp_path / "backups")
    assert res["status"] == "SKIP"


def test_restore_and_guard_launch(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('model = "gpt-6.2-astra"\nmodel_reasoning_effort = "medium"\n', encoding="utf-8")
    pol = {
        "agents": {
            "codex": {
                "config_paths": {"windows": str(cfg), "linux": str(cfg)},
                "allowed_models": ["gpt-6.2-astra"],
                "toml_settings": {"model_reasoning_effort": "low"},
                "subagents": 0,
                "swarms": 0,
            }
        }
    }
    bkp = tmp_path / "backups"
    core.apply_agent("codex", policy=pol, backup_root=bkp)
    assert 'model_reasoning_effort = "low"' in cfg.read_text(encoding="utf-8")

    restored = core.restore_agent("codex", backup_root=bkp)
    assert restored["ok"] is True
    assert 'model_reasoning_effort = "medium"' in cfg.read_text(encoding="utf-8")

    refusal_log = tmp_path / "refusals.jsonl"
    refused = core.guard_launch("codex", model="expensive-ultra", subagents=2, policy=pol, log_path=refusal_log)
    assert refused["ok"] is False
    assert refused["status"] == "REFUSED"
    assert refusal_log.is_file()


def test_strip_and_restore_antigravity(tmp_path):
    home = tmp_path / "home"
    skill_kept = home / ".gemini" / "skills" / "kept-skill"
    skill_drop = home / ".gemini" / "skills" / "extra-skill"
    mcp_drop = home / ".gemini" / "antigravity" / "mcp" / "extra-mcp"
    for d, payload in ((skill_kept, "keep"), (skill_drop, "drop-skill"), (mcp_drop, "drop-mcp")):
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(payload, encoding="utf-8")

    pol = {
        "agents": {
            "antigravity": {
                "allowed_skills": ["kept-skill"],
                "allowed_mcp_servers": [],
            }
        }
    }
    bkp = tmp_path / "backups"
    res = core.strip_agent("antigravity", policy=pol, backup_root=bkp, home=home)
    assert res["ok"] is True
    assert res["before_bytes"] > res["after_bytes"]
    assert res["stripped_count"] == 2
    assert skill_kept.is_dir()
    assert not skill_drop.exists()
    assert not mcp_drop.exists()

    restored = core.restore_agent("antigravity", backup_root=bkp)
    assert restored["ok"] is True
    assert skill_drop.is_dir()
    assert mcp_drop.is_dir()
