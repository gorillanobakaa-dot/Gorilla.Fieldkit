"""Core logic for fieldkit economy (A1-A3: policy, check, apply)."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

POLICY_PATH = Path(__file__).resolve().parent / "policy.yaml"
BACKUP_ROOT = Path.home() / ".fieldkit" / "economy_backups"


def load_policy(path: Path = POLICY_PATH) -> dict[str, Any]:
    """Load policy.yaml as a dict."""
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def platform_key() -> str:
    """Return 'windows' or 'linux' for config_paths lookup."""
    return "windows" if sys.platform.startswith("win") else "linux"


def resolve_config_path(agent_cfg: dict[str, Any]) -> Path | None:
    """Resolve the agent's config path for the current OS."""
    paths = agent_cfg.get("config_paths") or {}
    raw = paths.get(platform_key()) or paths.get("linux") or paths.get("windows")
    if not raw:
        return None
    return Path(os.path.expanduser(raw))


def _backup_file(agent: str, src: Path, backup_root: Path = BACKUP_ROOT) -> Path | None:
    """Create a timestamped backup of src before modifying it."""
    if not src.exists():
        return None
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest_dir = backup_root / agent / ts
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    shutil.copy2(src, dest)
    manifest = dest_dir / "manifest.json"
    manifest.write_text(
        json.dumps({"agent": agent, "source": str(src), "backup": str(dest), "timestamp": ts}, indent=2),
        encoding="utf-8",
    )
    return dest


def check_agent(agent: str, policy: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Check an agent's real config against policy.yaml. Returns list of rule results."""
    pol = policy or load_policy()
    agents = pol.get("agents") or {}
    if agent not in agents:
        return [{"agent": agent, "rule": "agent_known", "status": "FAIL", "detail": f"Unknown agent: {agent}", "fix": ""}]

    cfg = agents[agent]
    cfg_path = resolve_config_path(cfg)
    results: list[dict[str, str]] = []
    fix_cmd = f"fieldkit economy apply {agent}"

    if cfg_path is None or not cfg_path.exists():
        results.append({
            "agent": agent,
            "rule": "config_exists",
            "status": "SKIP",
            "detail": f"Config not found: {cfg_path}",
            "fix": "",
        })
        return results

    try:
        raw_text = cfg_path.read_text(encoding="utf-8")
    except OSError as exc:
        results.append({
            "agent": agent,
            "rule": "config_readable",
            "status": "SKIP",
            "detail": f"Cannot read {cfg_path}: {exc}",
            "fix": "",
        })
        return results

    if cfg_path.suffix == ".toml":
        data = tomllib.loads(raw_text)
        allowed_models = cfg.get("allowed_models") or []
        if allowed_models:
            cur_model = data.get("model")
            ok = cur_model in allowed_models
            results.append({
                "agent": agent,
                "rule": "allowed_model",
                "status": "PASS" if ok else "FAIL",
                "detail": f"model={cur_model!r} (allowed: {allowed_models})",
                "fix": "" if ok else fix_cmd,
            })
        for k, expected in (cfg.get("toml_settings") or {}).items():
            actual = data.get(k)
            ok = actual == expected
            results.append({
                "agent": agent,
                "rule": f"toml.{k}",
                "status": "PASS" if ok else "FAIL",
                "detail": f"{k}={actual!r} (expected {expected!r})",
                "fix": "" if ok else fix_cmd,
            })
    elif cfg_path.suffix == ".json":
        data = json.loads(raw_text) if raw_text.strip() else {}
        json_settings = cfg.get("json_settings") or {}
        if not json_settings:
            results.append({
                "agent": agent,
                "rule": "config_parsed",
                "status": "PASS",
                "detail": f"Parsed {cfg_path.name} ({len(raw_text)} bytes)",
                "fix": "",
            })
        for k, expected in json_settings.items():
            actual = data.get(k)
            ok = actual == expected
            results.append({
                "agent": agent,
                "rule": f"json.{k}",
                "status": "PASS" if ok else "FAIL",
                "detail": f"{k}={actual!r} (expected {expected!r})",
                "fix": "" if ok else fix_cmd,
            })
    return results


def _update_toml_top_level(text: str, updates: dict[str, Any]) -> str:
    """Idempotently update top-level string/bool/int keys in a TOML file."""
    lines = text.splitlines(keepends=True)
    remaining = dict(updates)
    out: list[str] = []
    in_table = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and not stripped.startswith("[["):
            in_table = True
        if not in_table:
            matched = False
            for k, v in list(remaining.items()):
                if re.match(rf"^{re.escape(k)}\s*=", stripped):
                    val_str = json.dumps(v) if isinstance(v, str) else str(v).lower() if isinstance(v, bool) else str(v)
                    out.append(f"{k} = {val_str}\n")
                    remaining.pop(k)
                    matched = True
                    break
            if matched:
                continue
        out.append(line)
    if remaining:
        prefix = []
        for k, v in remaining.items():
            val_str = json.dumps(v) if isinstance(v, str) else str(v).lower() if isinstance(v, bool) else str(v)
            prefix.append(f"{k} = {val_str}\n")
        out = prefix + out
    return "".join(out)


def apply_agent(agent: str, policy: dict[str, Any] | None = None, backup_root: Path = BACKUP_ROOT) -> dict[str, Any]:
    """Apply economy policy to an agent's config, with backup first and idempotent result."""
    pol = policy or load_policy()
    agents = pol.get("agents") or {}
    if agent not in agents:
        return {"agent": agent, "ok": False, "status": "FAIL", "detail": f"Unknown agent: {agent}"}

    cfg = agents[agent]
    if cfg.get("read_only"):
        return {"agent": agent, "ok": True, "status": "SKIP", "detail": "read_only=true; never weakens Claude settings"}

    cfg_path = resolve_config_path(cfg)
    if cfg_path is None or not cfg_path.exists():
        return {"agent": agent, "ok": True, "status": "SKIP", "detail": f"Config not found: {cfg_path}"}

    backup_path = _backup_file(agent, cfg_path, backup_root=backup_root)
    raw_text = cfg_path.read_text(encoding="utf-8")

    if cfg_path.suffix == ".toml":
        updates = dict(cfg.get("toml_settings") or {})
        if not updates:
            return {"agent": agent, "ok": True, "status": "SKIP", "detail": "No toml_settings to apply"}
        new_text = _update_toml_top_level(raw_text, updates)
        if new_text != raw_text:
            cfg_path.write_text(new_text, encoding="utf-8")
            return {"agent": agent, "ok": True, "status": "APPLIED", "backup": str(backup_path), "path": str(cfg_path)}
        return {"agent": agent, "ok": True, "status": "UNCHANGED", "path": str(cfg_path)}

    if cfg_path.suffix == ".json":
        updates = dict(cfg.get("json_settings") or {})
        if not updates:
            return {"agent": agent, "ok": True, "status": "SKIP", "detail": "No json_settings to apply"}
        data = json.loads(raw_text) if raw_text.strip() else {}
        changed = False
        for k, v in updates.items():
            if data.get(k) != v:
                data[k] = v
                changed = True
        if changed:
            cfg_path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
            return {"agent": agent, "ok": True, "status": "APPLIED", "backup": str(backup_path), "path": str(cfg_path)}
        return {"agent": agent, "ok": True, "status": "UNCHANGED", "path": str(cfg_path)}

    return {"agent": agent, "ok": True, "status": "SKIP", "detail": f"Unsupported config format: {cfg_path.suffix}"}
