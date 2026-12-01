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


def _dir_bytes(path: Path) -> int:
    """Return total byte size of files in a directory or a single file."""
    if path.is_file():
        return path.stat().st_size
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return 0


def strip_agent(
    agent: str,
    policy: dict[str, Any] | None = None,
    backup_root: Path = BACKUP_ROOT,
    dry_run: bool = False,
) -> dict[str, Any]:
    """List startup items with byte sizes and move non-allowed items aside with a restore manifest."""
    pol = policy or load_policy()
    agents = pol.get("agents") or {}
    if agent not in agents:
        return {"agent": agent, "ok": False, "status": "FAIL", "detail": f"Unknown agent: {agent}"}

    cfg = agents[agent]
    if cfg.get("read_only"):
        return {"agent": agent, "ok": True, "status": "SKIP", "detail": "read_only=true; never modifies Claude", "before_bytes": 0, "after_bytes": 0, "items": []}

    allowed_skills = set(cfg.get("allowed_skills") or [])
    allowed_mcp = set(cfg.get("allowed_mcp_servers") or [])
    items: list[dict[str, Any]] = []
    before_bytes = 0
    after_bytes = 0
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    strip_dir = backup_root / agent / ts / "stripped"
    manifest_entries: list[dict[str, str]] = []

    if agent in ("antigravity", "agy"):
        skills_dirs = [Path.home() / ".gemini" / "skills", Path.home() / ".gemini" / "antigravity" / "skills"]
        for sdir in skills_dirs:
            if not sdir.is_dir():
                continue
            for entry in sorted(sdir.iterdir()):
                if not entry.is_dir():
                    continue
                size = _dir_bytes(entry)
                before_bytes += size
                keep = entry.name in allowed_skills
                items.append({"kind": "skill", "name": entry.name, "bytes": size, "kept": keep, "path": str(entry)})
                if keep:
                    after_bytes += size
                elif not dry_run:
                    strip_dir.mkdir(parents=True, exist_ok=True)
                    dest = strip_dir / entry.name
                    shutil.move(str(entry), str(dest))
                    manifest_entries.append({"kind": "skill", "source": str(entry), "backup": str(dest)})
                else:
                    after_bytes += 0

    if agent == "codex":
        cfg_path = resolve_config_path(cfg)
        if cfg_path and cfg_path.exists():
            raw_text = cfg_path.read_text(encoding="utf-8")
            data = tomllib.loads(raw_text)
            for pname, pcfg in (data.get("plugins") or {}).items():
                enabled = bool(pcfg.get("enabled", False)) if isinstance(pcfg, dict) else False
                size = len(pname.encode("utf-8")) + 32
                if enabled:
                    before_bytes += size
                keep = pname in allowed_skills
                items.append({"kind": "plugin", "name": pname, "bytes": size, "kept": keep or not enabled})
                if enabled and keep:
                    after_bytes += size
            for mname, mcfg in (data.get("mcp_servers") or {}).items():
                size = len(json.dumps(mcfg).encode("utf-8"))
                before_bytes += size
                keep = mname in allowed_mcp
                items.append({"kind": "mcp_server", "name": mname, "bytes": size, "kept": keep})
                if keep:
                    after_bytes += size

    if manifest_entries and not dry_run:
        manifest_path = backup_root / agent / ts / "strip_manifest.json"
        manifest_path.write_text(json.dumps({"agent": agent, "timestamp": ts, "entries": manifest_entries}, indent=2), encoding="utf-8")

    return {
        "agent": agent,
        "ok": True,
        "status": "DRY_RUN" if dry_run else "STRIPPED",
        "before_bytes": before_bytes,
        "after_bytes": after_bytes,
        "items": items,
        "stripped_count": len(manifest_entries),
    }
