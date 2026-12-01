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
