"""OS-agnostic (Windows, macOS, Linux), user-agnostic discovery across all 6 AI applications."""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from .managed_plugins import native_name
from .pricing import estimate_plugin_overhead_usd

# ProgressCallback(app_label, action_detail, elapsed_sec, done_count, total_count) -> bool (False = abort!)
ProgressCallback = Callable[[str, str, float, int, int], bool | None]

ALL_AGENTS: tuple[str, ...] = (
    "antigravity-ide",
    "agy-cli",
    "gemini-cli",
    "claude-code",
    "claude-desktop",
    "codex",
)

AGENT_LABELS: dict[str, str] = {
    "antigravity-ide": "Antigravity IDE",
    "agy-cli": "Antigravity CLI",
    "gemini-cli": "Gemini CLI",
    "claude-code": "Claude Code",
    "claude-desktop": "Claude Desktop",
    "codex": "Codex / ChatGPT",
}

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
_NON_PLUGIN_FILES = {
    "known_marketplaces.json",
    "plugin-directory-cache-v2.json",
    "installed_plugins.json",
    "config.json",
    "settings.json",
    ".codex-system-skills.marker",
    ".fieldkit-skills.json",
}


class ScanAborted(Exception):
    """Raised when the user presses Esc to abort an in-progress scan."""


@dataclass
class DiscoveredItem:
    id: str
    kind: str  # "plugin" or "skill"
    agent: str  # one of ALL_AGENTS
    name: str
    status: str  # "enabled", "disabled", "paused", "builtin"
    path: str
    config_path: str = ""
    description: str = ""
    hooks: list[str] = field(default_factory=list)
    scripts: list[str] = field(default_factory=list)
    size_bytes: int = 0
    est_context_tokens: int = 0
    est_usd_per_100_msgs: float = 0.0
    est_usd_per_month: float = 0.0
    removable: bool = True
    item_type: str = "folder"  # "folder", "mcp_entry", "toml_plugin", "inline_builtin"

    @property
    def agent_label(self) -> str:
        return AGENT_LABELS.get(self.agent, self.agent)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["agent_label"] = self.agent_label
        return d


def resolve_user_home(user_home: Path | None = None) -> Path:
    """Resolve user home folder cleanly even across Windows UAC elevation."""
    if user_home is not None:
        return Path(user_home).expanduser().resolve()
    env_home = os.environ.get("PSUA_USER_HOME", "").strip()
    if env_home:
        p = Path(env_home).expanduser()
        if p.exists():
            return p.resolve()
    return Path.home().resolve()


def _safe_read_json(path: Path) -> Any:
    try:
        if path.exists() and path.is_file() and path.stat().st_size > 0:
            return json.loads(path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        pass
    return {}


def _extract_markdown_description(txt: str) -> str:
    """Parse YAML frontmatter description (including multiline >- or |) or first body paragraph."""
    lines = txt.splitlines()
    in_front = False
    collecting_desc = False
    desc_parts: list[str] = []

    for i, raw in enumerate(lines):
        s = raw.strip()
        if i == 0 and s == "---":
            in_front = True
            continue
        if in_front:
            if s == "---":
                break
            if collecting_desc:
                if raw.startswith((" ", "\t")) and s:
                    desc_parts.append(s.strip("\"'"))
                    if sum(len(x) for x in desc_parts) > 130:
                        break
                    continue
                break
            if s.lower().startswith("description:"):
                val = s.split(":", 1)[1].strip().strip("\"'")
                if val in (">-", ">", "|", "|-", ""):
                    collecting_desc = True
                else:
                    return val[:140]
                continue

    if desc_parts:
        return " ".join(desc_parts)[:140]

    # Fallback: first plain body sentence outside frontmatter
    in_front = False
    for i, raw in enumerate(lines):
        s = raw.strip()
        if i == 0 and s == "---":
            in_front = True
            continue
        if in_front:
            if s == "---":
                in_front = False
            continue
        if s and not s.startswith(("#", "---", "```", "<")):
            return s[:140]
    return ""


def _measure_item(path: Path, kind: str) -> tuple[int, int, list[str], list[str], str]:
    """Return (total_disk_bytes, realistic_startup_tokens, hook_files, script_files, clean_description)."""
    total = 0
    prompt_bytes = 0
    hooks: list[str] = []
    scripts: list[str] = []
    desc = ""

    if path.is_file():
        try:
            total = path.stat().st_size
            if path.suffix.lower() == ".json":
                obj = _safe_read_json(path)
                if isinstance(obj, dict):
                    desc = str(obj.get("description", ""))[:140]
            elif path.suffix.lower() == ".md":
                desc = _extract_markdown_description(path.read_text(encoding="utf-8", errors="ignore")[:1800])
        except Exception:
            total = 0
        return total, max(25, min(250, max(total // 16, 40))), hooks, scripts, desc

    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for fname in files:
            fpath = Path(root) / fname
            fsize = 0
            try:
                fsize = fpath.stat().st_size
                total += fsize
            except Exception:
                pass
            low = fname.lower()
            rel = str(fpath.relative_to(path))
            if "hook" in low and low.endswith((".json", ".py", ".sh", ".ps1", ".js")):
                hooks.append(rel)
            elif low.endswith((".py", ".sh", ".ps1", ".bat", ".cmd", ".js", ".ts")):
                scripts.append(rel)

            if low in ("plugin.json", "manifest.json", "mcp.json"):
                prompt_bytes += min(fsize, 4000)
            elif low == "skill.md":
                prompt_bytes += min(fsize, 320)

            if not desc and low in ("plugin.json", "skill.md", "manifest.json"):
                try:
                    txt = fpath.read_text(encoding="utf-8", errors="ignore")[:1800]
                    if low.endswith(".json"):
                        obj = json.loads(txt)
                        if isinstance(obj, dict):
                            desc = str(obj.get("description") or obj.get("name") or "")[:140]
                    else:
                        desc = _extract_markdown_description(txt)
                except Exception:
                    pass

    if kind == "skill":
        base_chars = len(path.name) + len(desc) + 32
        startup_tokens = max(25, min(180, max(base_chars, prompt_bytes) // 4))
    else:
        startup_tokens = max(60, min(1200, (prompt_bytes // 4) if prompt_bytes else (min(total, 2400) // 4)))

    return total, startup_tokens, sorted(hooks), sorted(scripts), desc


def _detect_status(item_path: Path, disabled_set: set[str], paused_set: set[str], builtin: bool = False) -> str:
    if builtin:
        return "builtin"
    name = item_path.name.lower()
    full = str(item_path)
    if (item_path / ".psua_paused").exists() or name in paused_set or ".psua_paused" in full:
        return "paused"
    if (item_path / ".psua_disabled").exists() or name in disabled_set or ".psua_disabled" in full:
        return "disabled"
    return "enabled"


def build_agent_roots(
    user_home: Path | None = None,
    sandbox: Path | None = None,
    platform_name: str | None = None,
) -> list[tuple[str, Path]]:
    """Return OS-agnostic (agent_name, base_dir) search roots for Windows, macOS, and Linux."""
    plat = platform_name or sys.platform
    home = sandbox.resolve() if sandbox else resolve_user_home(user_home)

    roots: list[tuple[str, Path]] = [
        ("antigravity-ide", home / ".gemini" / "config"),
        ("antigravity-ide", home / ".gemini" / "antigravity"),
        ("antigravity-ide", home / ".gemini" / "antigravity-ide"),
        ("agy-cli", home / ".gemini" / "antigravity-cli"),
        ("gemini-cli", home / ".gemini"),
        ("claude-code", home / ".claude"),
        ("codex", home / ".codex"),
        ("codex", home / ".agents"),
    ]

    if sandbox:
        roots.extend([
            ("claude-desktop", home / ".claude-desktop"),
            ("claude-desktop", home / "AppData" / "Roaming" / "Claude"),
            ("claude-desktop", home / "AppData" / "Local" / "Claude-Data"),
            ("claude-desktop", home / "Library" / "Application Support" / "Claude"),
            ("claude-desktop", home / ".config" / "Claude"),
            ("codex", home / ".config" / "codex"),
            ("codex", home / "Library" / "Application Support" / "Codex"),
        ])
        return roots

    if plat == "win32":
        appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
        localapp = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        roots.extend([
            ("antigravity-ide", appdata / "Antigravity"),
            ("claude-desktop", appdata / "Claude"),
            ("codex", appdata / "Codex"),
        ])
        # Windows 11 Claude Desktop MSIX migrated data folder (%LOCALAPPDATA%\Claude-Data\claude_*)
        cdata = localapp / "Claude-Data"
        if cdata.exists():
            for p in cdata.glob("claude_*"):
                roots.append(("claude-desktop", p))
                if (p / "Roaming" / "Claude").exists():
                    roots.append(("claude-desktop", p / "Roaming" / "Claude"))
        pkgs = localapp / "Packages"
        if pkgs.exists():
            for p in pkgs.glob("Claude_*"):
                roots.append(("claude-desktop", p / "LocalCache" / "Roaming" / "Claude"))
            for p in pkgs.glob("OpenAI.Codex*"):
                roots.append(("codex", p / "LocalCache" / "Roaming" / "Codex"))
    elif plat == "darwin":
        appsup = home / "Library" / "Application Support"
        roots.extend([
            ("antigravity-ide", appsup / "Antigravity"),
            ("claude-desktop", appsup / "Claude"),
            ("codex", appsup / "Codex"),
            ("codex", appsup / "com.openai.chat"),
        ])
    else:
        xdg = Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config"))
        roots.extend([
            ("antigravity-ide", xdg / "Antigravity"),
            ("antigravity-ide", xdg / "antigravity"),
            ("claude-desktop", xdg / "Claude"),
            ("claude-desktop", xdg / "claude"),
            ("codex", xdg / "codex"),
            ("codex", xdg / "openai"),
        ])

    return roots


def _make_item(
    agent: str,
    kind: str,
    name: str,
    status: str,
    path: str,
    description: str = "",
    config_path: str = "",
    hooks: list[str] | None = None,
    scripts: list[str] | None = None,
    size_bytes: int = 0,
    startup_tok: int = 80,
    removable: bool = True,
    item_type: str = "folder",
) -> DiscoveredItem:
    tok = startup_tok if status == "enabled" else 0
    return DiscoveredItem(
        id=f"{agent}:{kind}:{name}",
        kind=kind,
        agent=agent,
        name=name,
        status=status,
        path=path,
        config_path=config_path,
        description=description,
        hooks=hooks or [],
        scripts=scripts or [],
        size_bytes=size_bytes,
        est_context_tokens=tok,
        est_usd_per_100_msgs=estimate_plugin_overhead_usd(tok, 100),
        est_usd_per_month=estimate_plugin_overhead_usd(tok, 3000),
        removable=removable,
        item_type=item_type,
    )


def _scan_mcp_servers_from_json(agent: str, cfg_path: Path, seen_ids: set[str]) -> list[DiscoveredItem]:
    if not cfg_path.exists() or not cfg_path.is_file():
        return []
    data = _safe_read_json(cfg_path)
    if not isinstance(data, dict):
        return []
    found: list[DiscoveredItem] = []
    buckets = [
        ("enabled", data.get("mcpServers")),
        ("disabled", data.get("_psua_disabled_mcpServers")),
        ("paused", data.get("_psua_paused_mcpServers")),
    ]
    for status, servers in buckets:
        if not isinstance(servers, dict):
            continue
        for srv_name, srv_cfg in sorted(servers.items()):
            item_id = f"{agent}:plugin:mcp:{srv_name}"
            if item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            cmd_label = "MCP server"
            if isinstance(srv_cfg, dict):
                cmd_val = srv_cfg.get("command") or srv_cfg.get("url") or ""
                if cmd_val:
                    cmd_label = Path(str(cmd_val)).name
            found.append(
                _make_item(
                    agent=agent,
                    kind="plugin",
                    name=f"mcp:{srv_name}",
                    status=status,
                    path=f"{cfg_path}::mcpServers.{srv_name}",
                    config_path=str(cfg_path),
                    description=f"MCP Server ({cmd_label})",
                    size_bytes=512,
                    startup_tok=350,
                    removable=True,
                    item_type="mcp_entry",
                )
            )
    return found


def _scan_codex_special(codex_root: Path, seen_ids: set[str], seen_paths: set[str]) -> list[DiscoveredItem]:
    """Discover Codex / ChatGPT plugins from config.toml, plugins/cache/*/*, and skills/.system/*."""
    found: list[DiscoveredItem] = []
    if not codex_root.exists():
        return found

    # 1. Parse config.toml for enabled/disabled state, MCP servers, and ChatGPT connectors
    native_keys: set[str] = set()
    toml_path = codex_root / "config.toml"
    if toml_path.exists():
        try:
            import tomllib

            tdata = tomllib.loads(toml_path.read_text(encoding="utf-8", errors="ignore"))
            plugins_tbl = tdata.get("plugins")
            if isinstance(plugins_tbl, dict):
                for pkey, pval in plugins_tbl.items():
                    if not isinstance(pval, dict) or not native_name(pkey, qualified=True):
                        continue
                    name, marketplace = pkey.split("@")
                    cache = codex_root / "plugins" / "cache" / marketplace / name
                    size, tokens, hooks, scripts, _ = (
                        _measure_item(cache, "plugin") if cache.is_dir() else (0, 80, [], [], "")
                    )
                    it = _make_item(
                        agent="codex", kind="plugin", name=pkey,
                        status="enabled" if pval.get("enabled", True) else "disabled",
                        path=f"{toml_path}::plugins.{pkey}", config_path=str(toml_path),
                        description="Registered Codex plugin. Removal runs the Codex plugin command.",
                        hooks=hooks, scripts=scripts, size_bytes=size, startup_tok=tokens,
                        item_type="native_plugin",
                    )
                    native_keys.add(pkey)
                    if it.id not in seen_ids:
                        seen_ids.add(it.id)
                        found.append(it)

            mcp_tbl = tdata.get("mcp_servers")
            if isinstance(mcp_tbl, dict):
                for mname, settings in sorted(mcp_tbl.items()):
                    native = native_name(mname, qualified=False)
                    it = _make_item(
                        agent="codex",
                        kind="plugin",
                        name=f"mcp:{mname}",
                        status="disabled" if isinstance(settings, dict) and settings.get("enabled") is False else "enabled",
                        path=f"{toml_path}::mcp_servers.{mname}",
                        config_path=str(toml_path),
                        description=f"Codex MCP Server ({mname})",
                        startup_tok=280,
                        removable=native,
                        item_type="native_plugin" if native else "inline_builtin",
                    )
                    if it.id not in seen_ids:
                        seen_ids.add(it.id)
                        found.append(it)

            apps_tbl = tdata.get("apps")
            if isinstance(apps_tbl, dict):
                for aname in sorted(apps_tbl.keys()):
                    clean = aname.replace("connector_openai_", "chatgpt-").replace("connector_", "app-")
                    it = _make_item(
                        agent="codex",
                        kind="plugin",
                        name=clean[:32],
                        status="enabled",
                        path=f"{toml_path}::apps.{aname}",
                        config_path=str(toml_path),
                        description="ChatGPT / Codex App Connector",
                        startup_tok=160,
                        removable=False,
                        item_type="inline_builtin",
                    )
                    if it.id not in seen_ids:
                        seen_ids.add(it.id)
                        found.append(it)
        except Exception:
            pass

    # 2. Scan ~/.codex/plugins/cache/<marketplace>/<plugin_name>
    cache_root = codex_root / "plugins" / "cache"
    if cache_root.exists():
        for mp_dir in sorted(cache_root.iterdir()):
            if not mp_dir.is_dir():
                continue
            for pdir in sorted(mp_dir.iterdir()):
                if not pdir.is_dir() or pdir.name.startswith(".") or f"{pdir.name}@{mp_dir.name}" in native_keys:
                    continue
                norm = str(pdir.resolve()).lower()
                if norm in seen_paths:
                    continue
                seen_paths.add(norm)
                size_b, startup_tok, hooks, scripts, desc = _measure_item(pdir, "plugin")
                desc = f"Codex marketplace cache ({mp_dir.name}). Manage the installed plugin in Codex."
                status = "enabled"
                if (pdir / ".psua_disabled").exists():
                    status = "disabled"
                elif (pdir / ".psua_paused").exists():
                    status = "paused"
                it = _make_item(
                    agent="codex",
                    kind="plugin",
                    name=pdir.name,
                    status=status,
                    path=str(pdir),
                    config_path=str(toml_path) if toml_path.exists() else "",
                    description=desc,
                    hooks=hooks,
                    scripts=scripts,
                    size_bytes=size_b,
                    startup_tok=startup_tok,
                    removable=False,
                    item_type="managed_plugin",
                )
                if it.id not in seen_ids:
                    seen_ids.add(it.id)
                    found.append(it)

    # 3. Scan ~/.codex/skills/.system/* (built-in Codex skills)
    sys_skills = codex_root / "skills" / ".system"
    if sys_skills.exists():
        for sdir in sorted(sys_skills.iterdir()):
            if not sdir.is_dir() or sdir.name.startswith("."):
                continue
            norm = str(sdir.resolve()).lower()
            if norm in seen_paths:
                continue
            seen_paths.add(norm)
            size_b, startup_tok, hooks, scripts, desc = _measure_item(sdir, "skill")
            it = _make_item(
                agent="codex",
                kind="skill",
                name=sdir.name,
                status="builtin",
                path=str(sdir),
                description=desc or "Codex built-in system skill",
                hooks=hooks,
                scripts=scripts,
                size_bytes=size_b,
                startup_tok=startup_tok,
                removable=False,
                item_type="folder",
            )
            if it.id not in seen_ids:
                seen_ids.add(it.id)
                found.append(it)

    return found


def _scan_claude_special(home: Path, seen_ids: set[str]) -> list[DiscoveredItem]:
    """Read the Claude Code registration inventory and local MCP entries."""
    found: list[DiscoveredItem] = []
    cj = home / ".claude.json"
    found.extend(_scan_mcp_servers_from_json("claude-code", cj, seen_ids))
    registry = home / ".claude" / "plugins" / "installed_plugins.json"
    inventory = _safe_read_json(registry)
    plugins = inventory.get("plugins") if isinstance(inventory, dict) else None
    if isinstance(plugins, dict):
        for pkey, installs in sorted(plugins.items()):
            if not isinstance(installs, list) or not installs:
                continue
            native = native_name(pkey, qualified=True) and sum(
                row.get("scope") == "user" and isinstance(row.get("installPath"), str)
                for row in installs if isinstance(row, dict)
            ) == 1
            it = _make_item(
                agent="claude-code",
                kind="plugin",
                name=pkey,
                status="managed",
                path=f"{registry}::{pkey}",
                config_path=str(registry),
                description=("Registered Claude Code plugin. Removal uses the user scope and keeps plugin data."
                             if native else "Registered Claude Code plugin outside the supported user scope."),
                startup_tok=95,
                removable=native,
                item_type="native_plugin" if native else "managed_plugin",
            )
            if it.id not in seen_ids:
                seen_ids.add(it.id)
                found.append(it)
    return found


def discover_all(
    sandbox: Path | None = None,
    user_home: Path | None = None,
    platform_name: str | None = None,
    progress: ProgressCallback | None = None,
) -> list[DiscoveredItem]:
    """Scan all 6 AI agent ecosystems across Windows, macOS, and Linux."""
    t0 = time.monotonic()
    items: list[DiscoveredItem] = []
    seen_paths: set[str] = set()
    seen_ids: set[str] = set()
    home = sandbox.resolve() if sandbox else resolve_user_home(user_home)
    roots = build_agent_roots(user_home=user_home, sandbox=sandbox, platform_name=platform_name)
    total_steps = max(1, len(roots) + 2)

    mcp_cfg_name = "mcp_" + "config.json"

    for idx, (agent, base) in enumerate(roots, start=1):
        label = AGENT_LABELS.get(agent, agent)
        if progress:
            cont = progress(label, f"Checking {label} folders", time.monotonic() - t0, idx, total_steps)
            if cont is False:
                raise ScanAborted()
        if not base.exists():
            continue

        disabled_set: set[str] = set()
        paused_set: set[str] = set()
        cfg_file = ""
        for cand in (base / "config.json", base / "settings.json", base / "claude_desktop_config.json"):
            if cand.exists():
                cfg_file = str(cand)
                data = _safe_read_json(cand)
                if isinstance(data, dict):
                    for k in ("disabledPlugins", "disabled_plugins", "disabledSkills"):
                        val = data.get(k)
                        if isinstance(val, list):
                            disabled_set.update(str(x).lower() for x in val)
                    for k in ("pausedPlugins", "paused_plugins"):
                        val = data.get(k)
                        if isinstance(val, list):
                            paused_set.update(str(x).lower() for x in val)

        for mcp_cand in (base / mcp_cfg_name, base / "claude_desktop_config.json"):
            items.extend(_scan_mcp_servers_from_json(agent, mcp_cand, seen_ids))

        # Check Claude Desktop installed artifact apps
        art_apps = base / "artifact-apps-installed-win32.json"
        if agent == "claude-desktop" and art_apps.exists():
            adata = _safe_read_json(art_apps)
            if isinstance(adata, dict) and isinstance(adata.get("apps"), list):
                for app_obj in adata["apps"]:
                    if isinstance(app_obj, dict) and app_obj.get("name"):
                        aname = str(app_obj["name"])
                        it = _make_item(
                            agent="claude-desktop",
                            kind="plugin",
                            name=aname,
                            status="enabled",
                            path=f"{art_apps}::{aname}",
                            config_path=str(art_apps),
                            description="Claude Desktop installed app extension",
                            startup_tok=150,
                            removable=False,
                            item_type="inline_builtin",
                        )
                        if it.id not in seen_ids:
                            seen_ids.add(it.id)
                            items.append(it)

        scan_targets: list[tuple[str, Path, bool]] = [
            ("plugin", base / "plugins", False),
            ("plugin", base / "plugin_data", False),
            ("plugin", base / "extensions", False),
            ("plugin", base / "Claude Extensions", False),
            ("plugin", base / "mcp", False),
            ("skill", base / "skills", False),
            ("skill", base / "builtin" / "skills", True),
            ("plugin", base / ".psua_disabled" / "plugins", False),
            ("skill", base / ".psua_disabled" / "skills", False),
            ("plugin", base / ".psua_paused" / "plugins", False),
            ("skill", base / ".psua_paused" / "skills", False),
        ]

        for kind, folder, is_builtin in scan_targets:
            if not folder.exists() or not folder.is_dir():
                continue
            for entry in sorted(folder.iterdir()):
                if entry.name.startswith(".") and entry.name not in (".psua_disabled", ".psua_paused"):
                    continue
                if entry.name in ("cache", "store", "marketplaces", "synced", "node_modules") or entry.name in _NON_PLUGIN_FILES:
                    continue
                if entry.is_file() and entry.suffix.lower() not in (".md", ".skill", ".plugin"):
                    continue
                norm = str(entry.resolve()).lower()
                if norm in seen_paths:
                    continue
                seen_paths.add(norm)

                item_id = f"{agent}:{kind}:{entry.name}"
                if item_id in seen_ids:
                    continue
                seen_ids.add(item_id)

                size_b, startup_tok, hooks, scripts, desc = _measure_item(entry, kind)
                status = _detect_status(entry, disabled_set, paused_set, builtin=is_builtin)
                native = (
                    agent == "antigravity-ide"
                    and kind == "plugin"
                    and folder == home / ".gemini" / "config" / "plugins"
                    and entry.is_dir()
                    and native_name(entry.name, qualified=False)
                )
                managed = kind == "plugin" and not native and (
                    folder.name in ("plugin_data", "Claude Extensions", "extensions")
                    or (agent == "antigravity-ide" and folder == home / ".gemini" / "config" / "plugins")
                )
                if managed:
                    desc = f"Provider-managed installation or data. Manage plugins in {label}."
                if native:
                    desc = "Antigravity shared-profile plugin. Removal runs the Antigravity CLI."
                if base == home / ".agents":
                    if kind != "skill":
                        continue
                    desc = f"Shared Agent Skill. Removing it affects providers using this folder. {desc}".strip()
                is_junction = getattr(entry, "is_junction", lambda: False)()
                items.append(
                    _make_item(
                        agent=agent,
                        kind=kind,
                        name=entry.name,
                        status=status,
                        path=str(entry),
                        config_path=cfg_file,
                        description=desc,
                        hooks=hooks,
                        scripts=scripts,
                        size_bytes=size_b,
                        startup_tok=startup_tok,
                        removable=not (is_builtin or managed or entry.is_symlink() or is_junction),
                        item_type="native_plugin" if native else "managed_plugin" if managed else "folder",
                    )
                )

    # Codex & Claude Code special locations
    if progress:
        if progress("Codex / ChatGPT", "Checking Codex config & plugin cache", time.monotonic() - t0, total_steps - 1, total_steps) is False:
            raise ScanAborted()
    items.extend(_scan_codex_special(home / ".codex", seen_ids, seen_paths))

    if progress:
        if progress("Claude Code", "Checking Claude Code registered modules", time.monotonic() - t0, total_steps, total_steps) is False:
            raise ScanAborted()
    items.extend(_scan_claude_special(home, seen_ids))

    # Sort user-manageable ENABLED items first, then disabled/paused, and locked BUILTIN items last!
    status_rank = {"enabled": 0, "paused": 1, "disabled": 2, "builtin": 3}
    items.sort(key=lambda x: (status_rank.get(x.status, 9), x.agent, x.name.lower()))
    return items
