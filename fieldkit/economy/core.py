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
from fieldkit.core.settings import load_yaml


POLICY_PATH = Path(__file__).resolve().parent / "policy.yaml"
BACKUP_ROOT = Path.home() / ".fieldkit" / "economy_backups"


def load_policy(path: Path = POLICY_PATH) -> dict[str, Any]:
    """Load policy.yaml as a dict."""
    return load_yaml(Path(path).read_text(encoding="utf-8")) or {}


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
        allowed = cfg.get("allowed_models") or []
        if allowed and tomllib.loads(raw_text).get("model") not in allowed:
            updates["model"] = allowed[0]       # top-level `model = "..."` in config.toml is Codex's default model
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


def not_checked(results):
    """The line a check with only skipped agents owes its reader, or an empty text."""
    skipped = all(r["status"] == "SKIP" for r in results)
    return "NOT CHECKED: none of these agents has a config on this computer\n" if skipped else ""


def _codex_items(cfg, allowed_skills, allowed_mcp):
    """What Codex starts from its config.toml. Listed only: nothing of that file is moved. -> (items, bytes now)"""
    path = resolve_config_path(cfg)
    if not (path and path.exists()):
        return [], 0
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    items, total = [], 0
    for name, plugin in (data.get("plugins") or {}).items():
        on = isinstance(plugin, dict) and bool(plugin.get("enabled", False))
        size = len(name.encode("utf-8")) + 32
        total += size if on else 0
        items.append({"kind": "plugin", "name": name, "bytes": size, "kept": name in allowed_skills or not on})
    for name, server in (data.get("mcp_servers") or {}).items():
        size = len(json.dumps(server).encode("utf-8"))
        total += size
        items.append({"kind": "mcp_server", "name": name, "bytes": size, "kept": name in allowed_mcp})
    return items, total


def strip_agent(
    agent: str,
    policy: dict[str, Any] | None = None,
    backup_root: Path = BACKUP_ROOT,
    dry_run: bool = False,
    home: Path | None = None,
) -> dict[str, Any]:
    """List startup items with byte sizes and move non-allowed items aside with a restore manifest."""
    pol = policy or load_policy()
    agents = pol.get("agents") or {}
    if agent not in agents:
        return {"agent": agent, "ok": False, "status": "FAIL", "detail": f"Unknown agent: {agent}"}

    cfg = agents[agent]
    if cfg.get("read_only"):
        return {"agent": agent, "ok": True, "status": "SKIP", "detail": "read_only=true; never modifies Claude", "before_bytes": 0, "after_bytes": 0, "items": []}

    home_dir = home or Path.home()
    allowed_skills = set(cfg.get("allowed_skills") or [])
    allowed_mcp = set(cfg.get("allowed_mcp_servers") or [])
    items: list[dict[str, Any]] = []
    before_bytes = 0
    after_bytes = 0
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    strip_dir = backup_root / agent / ts / "stripped"
    manifest_entries: list[dict[str, str]] = []

    if agent in ("antigravity", "agy"):
        scan_dirs: list[tuple[str, Path, set[str]]] = [
            ("skill", home_dir / ".gemini" / "skills", allowed_skills),
        ]
        if agent == "antigravity":
            scan_dirs.extend([
                ("skill", home_dir / ".gemini" / "antigravity" / "skills", allowed_skills),
                ("mcp_server", home_dir / ".gemini" / "antigravity" / "mcp", allowed_mcp),
                ("builtin_skill", home_dir / ".gemini" / "antigravity" / "builtin" / "skills", allowed_skills),
                ("plugin", home_dir / ".gemini" / "antigravity" / "builtin" / "plugins", allowed_skills),
            ])
        else:
            scan_dirs.extend([
                ("builtin_skill", home_dir / ".gemini" / "antigravity-cli" / "builtin" / "skills", allowed_skills),
                ("plugin", home_dir / ".gemini" / "antigravity-cli" / "builtin" / "plugins", allowed_skills),
            ])

        for kind, sdir, allow_set in scan_dirs:
            if not sdir.is_dir():
                continue
            for entry in sorted(sdir.iterdir()):
                if not entry.is_dir():
                    continue
                size = _dir_bytes(entry)
                before_bytes += size
                keep = entry.name in allow_set
                items.append({"kind": kind, "name": entry.name, "bytes": size, "kept": keep, "path": str(entry)})
                if keep:
                    after_bytes += size
                elif not dry_run:
                    strip_dir.mkdir(parents=True, exist_ok=True)
                    dest = strip_dir / kind / entry.name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(entry), str(dest))
                    manifest_entries.append({"kind": kind, "source": str(entry), "backup": str(dest)})

    if agent == "codex":
        items, before_bytes = _codex_items(cfg, allowed_skills, allowed_mcp)
        after_bytes = before_bytes
    listed_only = agent == "codex" and any(not i["kept"] for i in items)
    if manifest_entries and not dry_run:
        manifest_path = backup_root / agent / ts / "strip_manifest.json"
        manifest_path.write_text(json.dumps({"agent": agent, "timestamp": ts, "entries": manifest_entries}, indent=2), encoding="utf-8")

    return {
        "agent": agent,
        "ok": True,
        "status": "DRY_RUN" if dry_run else "LISTED ONLY, NOTHING REMOVED" if listed_only else "STRIPPED",
        "before_bytes": before_bytes,
        "after_bytes": after_bytes,
        "items": items,
        "stripped_count": len(manifest_entries),
    }


def restore_agent(agent: str, backup_root: Path = BACKUP_ROOT) -> dict[str, Any]:
    """Undo the latest apply and strip for an agent from its backup manifests (A6)."""
    agent_dir = backup_root / agent
    if not agent_dir.is_dir():
        return {"agent": agent, "ok": False, "status": "FAIL", "detail": f"No backups found for {agent}"}
    snapshots = sorted([d for d in agent_dir.iterdir() if d.is_dir()], reverse=True)
    if not snapshots:
        return {"agent": agent, "ok": False, "status": "FAIL", "detail": f"No backup snapshots for {agent}"}

    latest = snapshots[0]
    restored: list[str] = []
    manifest_file = next((d / "manifest.json" for d in snapshots if (d / "manifest.json").is_file()), None)
    if manifest_file is not None:
        m = json.loads(manifest_file.read_text(encoding="utf-8"))
        src, bkp = Path(m["source"]), Path(m["backup"])
        if bkp.is_file():
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(bkp, src)
            restored.append(str(src))

    strip_manifest = next((d / "strip_manifest.json" for d in snapshots if (d / "strip_manifest.json").is_file()), None)
    if strip_manifest is not None:
        sm = json.loads(strip_manifest.read_text(encoding="utf-8"))
        for entry in sm.get("entries") or []:
            src, bkp = Path(entry["source"]), Path(entry["backup"])
            if bkp.exists() and not src.exists():
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(bkp), str(src))
                restored.append(str(src))

    return {"agent": agent, "ok": True, "status": "RESTORED", "restored": restored, "snapshot": latest.name}


REFUSAL_LOG = Path.home() / ".fieldkit" / "economy_refusals.jsonl"


_THINKING_ORDER = {"off": 0, "low": 1, "medium": 2, "high": 3, "xhigh": 4}


def enforce_launch(
    agent: str,
    model: str | None = None,
    thinking: str | None = None,
    subagents: int = 0,
    swarms: int = 0,
    policy: dict[str, Any] | None = None,
    log_path: Path = REFUSAL_LOG,
) -> dict[str, Any]:
    """Refuse subagent/swarm launches, thinking levels, or models above policy, logging every refusal (A5)."""
    pol = policy or load_policy()
    cfg = (pol.get("agents") or {}).get(agent) or {}
    reasons: list[str] = []
    if subagents > int(cfg.get("subagents", 0)):
        reasons.append(f"subagents={subagents} exceeds policy ({cfg.get('subagents', 0)})")
    if swarms > int(cfg.get("swarms", 0)):
        reasons.append(f"swarms={swarms} exceeds policy ({cfg.get('swarms', 0)})")
    allowed = cfg.get("allowed_models") or []
    if model and allowed and model not in allowed:
        reasons.append(f"model={model!r} not in allowed_models {allowed}")
    max_think = str(cfg.get("max_thinking") or "").lower()
    if thinking and max_think and _THINKING_ORDER.get(thinking.lower(), 99) > _THINKING_ORDER.get(max_think, 99):
        reasons.append(f"thinking={thinking!r} exceeds max_thinking={max_think!r}")

    if reasons:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "agent": agent,
            "model": model,
            "subagents": subagents,
            "swarms": swarms,
            "reasons": reasons,
        }
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        way = (f"the limit is written in {POLICY_PATH} under agents.{agent}.subagents (also swarms, allowed_models, "
               "max_thinking): ask Zero with `fieldkit zero send` to change it; do not stop")
        return {"ok": False, "status": "REFUSED", "agent": agent, "reasons": reasons, "next": way}
    return {"ok": True, "status": "ALLOWED", "agent": agent}
