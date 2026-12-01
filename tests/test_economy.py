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
    refused = core.enforce_launch("codex", model="expensive-ultra", subagents=2, policy=pol, log_path=refusal_log)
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


def test_every_check_can_fail(tmp_path):
    """Prove each check_agent rule detects a violation (A7 mutation requirement)."""
    # 1. Unknown agent
    res_unknown = core.check_agent("nonexistent-agent", policy={"agents": {}})
    assert res_unknown[0]["rule"] == "agent_known"
    assert res_unknown[0]["status"] == "FAIL"

    # 2. TOML allowed_model and toml.<key>
    toml_cfg = tmp_path / "config.toml"
    toml_cfg.write_text('model = "expensive-opus"\nmodel_reasoning_effort = "high"\n', encoding="utf-8")
    pol_toml = {
        "agents": {
            "codex": {
                "config_paths": {"windows": str(toml_cfg), "linux": str(toml_cfg)},
                "allowed_models": ["gpt-6.2-astra"],
                "toml_settings": {"model_reasoning_effort": "low"},
            }
        }
    }
    res_toml = core.check_agent("codex", policy=pol_toml)
    by_rule = {r["rule"]: r for r in res_toml}
    assert by_rule["allowed_model"]["status"] == "FAIL"
    assert by_rule["toml.model_reasoning_effort"]["status"] == "FAIL"

    # 3. JSON json.<key>
    json_cfg = tmp_path / "settings.json"
    json_cfg.write_text(json.dumps({"model": "expensive-model", "subagents": 4}), encoding="utf-8")
    pol_json = {
        "agents": {
            "kiro": {
                "config_paths": {"windows": str(json_cfg), "linux": str(json_cfg)},
                "json_settings": {"model": "cheap-model", "subagents": 0},
            }
        }
    }
    res_json = core.check_agent("kiro", policy=pol_json)
    by_rule_j = {r["rule"]: r for r in res_json}
    assert by_rule_j["json.model"]["status"] == "FAIL"
    assert by_rule_j["json.subagents"]["status"] == "FAIL"


def test_guard_launch_allows_compliant_and_logs_refusal(tmp_path):
    pol = {
        "agents": {
            "agy": {
                "allowed_models": ["gemini-4-hydrogen"],
                "max_thinking": "low",
                "subagents": 0,
                "swarms": 0,
            }
        }
    }
    log = tmp_path / "refusals.jsonl"
    ok = core.enforce_launch("agy", model="gemini-4-hydrogen", thinking="low", subagents=0, swarms=0, policy=pol, log_path=log)
    assert ok["ok"] is True
    assert ok["status"] == "ALLOWED"
    assert not log.exists()

    bad = core.enforce_launch("agy", model="gemini-4-neon", thinking="high", subagents=1, swarms=1, policy=pol, log_path=log)
    assert bad["ok"] is False
    assert bad["status"] == "REFUSED"
    assert len(bad["reasons"]) == 4
    assert log.is_file()


def test_cli_exit_codes(tmp_path, monkeypatch):
    from fieldkit.economy import cli as ecocli

    cfg = tmp_path / "config.toml"
    cfg.write_text('model = "bad-model"\n', encoding="utf-8")
    pol = {
        "agents": {
            "codex": {
                "config_paths": {"windows": str(cfg), "linux": str(cfg)},
                "allowed_models": ["good-model"],
                "toml_settings": {"model": "good-model"},
            }
        }
    }
    monkeypatch.setattr(core, "load_policy", lambda: pol)
    monkeypatch.setattr(core, "BACKUP_ROOT", tmp_path / "backups")
    assert ecocli.main(["check", "codex"]) == 3
    assert ecocli.main(["apply", "codex"]) == 0
    assert ecocli.main(["check", "codex"]) == 0


def test_apply_codex_switches_a_disallowed_model_to_the_first_allowed(tmp_path):
    from fieldkit.economy import core
    cfg = tmp_path / "config.toml"
    cfg.write_text('model = "gpt-6.2-astra"
', encoding="utf-8")
    policy = {"agents": {"codex": {"config_paths": {"windows": str(cfg), "linux": str(cfg)},
                                   "allowed_models": ["gpt-5.6-luna"], "toml_settings": {}}}}
    core.apply_agent("codex", policy, backup_root=tmp_path / "bk")
    assert 'model = "gpt-5.6-luna"' in cfg.read_text(encoding="utf-8")
