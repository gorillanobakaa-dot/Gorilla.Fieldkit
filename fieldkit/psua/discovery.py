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


def _frontmatter(lines: list[str]) -> list[str]:
    """The lines between the opening --- on the first line and the next ---; none when there is no frontmatter."""
    if not lines or lines[0].strip() != "---":
        return []
    block: list[str] = []
    for raw in lines[1:]:
        if raw.strip() == "---":
            break
        block.append(raw)
    return block


def _front_description(lines: list[str]) -> str | None:
    """The description of a YAML frontmatter block (one line, or a folded block after >- or |), else None."""
    collecting_desc = False
    desc_parts: list[str] = []
    for raw in _frontmatter(lines):
        s = raw.strip()
        if collecting_desc:
            if not _collect_desc_line(raw, s, desc_parts):
                break
            continue
        if s.lower().startswith("description:"):
            val = s.split(":", 1)[1].strip().strip("\"'")
            if val not in (">-", ">", "|", "|-", ""):
                return val[:140]
            collecting_desc = True
    return " ".join(desc_parts)[:140] if desc_parts else None


def _collect_desc_line(raw: str, s: str, desc_parts: list[str]) -> bool:
    """Add one indented line of a folded description; False when the description is over (or long enough)."""
    if not (raw.startswith((" ", "\t")) and s):
        return False
    desc_parts.append(s.strip("\"'"))
    return sum(len(x) for x in desc_parts) <= 130


def _first_body_line(lines: list[str]) -> str:
    """The first plain line outside the frontmatter."""
    in_front = False
    for i, raw in enumerate(lines):
        s = raw.strip()
        if i == 0 and s == "---":
            in_front = True
            continue
        if in_front:
            in_front = s != "---"
            continue
        if s and not s.startswith(("#", "---", "```", "<")):
            return s[:140]
    return ""


def _extract_markdown_description(txt: str) -> str:
    """Parse YAML frontmatter description (including multiline >- or |) or first body paragraph."""
    lines = txt.splitlines()
    front = _front_description(lines)
    return front if front is not None else _first_body_line(lines)


def _measure_file(path: Path) -> tuple[int, int, list[str], list[str], str]:
    total = 0
    desc = ""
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
    return total, max(25, min(250, max(total // 16, 40))), [], [], desc


def _file_size(fpath: Path) -> int:
    try:
        return fpath.stat().st_size
    except Exception:
        return 0


def _prompt_bytes(low: str, fsize: int) -> int:
    """How much of one file a program reads into the start of a conversation (a manifest, a skill header)."""
    if low in ("plugin.json", "manifest.json", "mcp.json"):
        return min(fsize, 4000)
    return min(fsize, 320) if low == "skill.md" else 0


def _file_description(fpath: Path, low: str) -> str:
    """The description a plugin manifest or SKILL.md holds, "" when it holds none or cannot be read."""
    try:
        txt = fpath.read_text(encoding="utf-8", errors="ignore")[:1800]
        if not low.endswith(".json"):
            return _extract_markdown_description(txt)
        obj = json.loads(txt)
        return str(obj.get("description") or obj.get("name") or "")[:140] if isinstance(obj, dict) else ""
    except Exception:
        return ""


def _startup_tokens(kind: str, path: Path, desc: str, prompt_bytes: int, total: int) -> int:
    if kind == "skill":
        base_chars = len(path.name) + len(desc) + 32
        return max(25, min(180, max(base_chars, prompt_bytes) // 4))
    return max(60, min(1200, (prompt_bytes // 4) if prompt_bytes else (min(total, 2400) // 4)))


def _measure_item(path: Path, kind: str) -> tuple[int, int, list[str], list[str], str]:
    """Return (total_disk_bytes, realistic_startup_tokens, hook_files, script_files, clean_description)."""
    if path.is_file():
        return _measure_file(path)
    total = 0
    prompt_bytes = 0
    hooks: list[str] = []
    scripts: list[str] = []
    desc = ""
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for fname in files:
            fpath = Path(root) / fname
            fsize = _file_size(fpath)
            total += fsize
            low = fname.lower()
            rel = str(fpath.relative_to(path))
            if "hook" in low and low.endswith((".json", ".py", ".sh", ".ps1", ".js")):
                hooks.append(rel)
            elif low.endswith((".py", ".sh", ".ps1", ".bat", ".cmd", ".js", ".ts")):
                scripts.append(rel)
            prompt_bytes += _prompt_bytes(low, fsize)
            if not desc and low in ("plugin.json", "skill.md", "manifest.json"):
                desc = _file_description(fpath, low)
    return total, _startup_tokens(kind, path, desc, prompt_bytes, total), sorted(hooks), sorted(scripts), desc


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


def _sandbox_roots(home: Path) -> list[tuple[str, Path]]:
    return [
        ("claude-desktop", home / ".claude-desktop"),
        ("claude-desktop", home / "AppData" / "Roaming" / "Claude"),
        ("claude-desktop", home / "AppData" / "Local" / "Claude-Data"),
        ("claude-desktop", home / "Library" / "Application Support" / "Claude"),
        ("claude-desktop", home / ".config" / "Claude"),
        ("codex", home / ".config" / "codex"),
        ("codex", home / "Library" / "Application Support" / "Codex"),
    ]


def _windows_roots(home: Path) -> list[tuple[str, Path]]:
    appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
    localapp = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
    roots = [
        ("antigravity-ide", appdata / "Antigravity"),
        ("claude-desktop", appdata / "Claude"),
        ("codex", appdata / "Codex"),
    ]
    # Windows 11 Claude Desktop MSIX migrated data folder (%LOCALAPPDATA%\Claude-Data\claude_*)
    cdata = localapp / "Claude-Data"
    if cdata.exists():
        for p in cdata.glob("claude_*"):
            roots.append(("claude-desktop", p))
            if (p / "Roaming" / "Claude").exists():
                roots.append(("claude-desktop", p / "Roaming" / "Claude"))
    pkgs = localapp / "Packages"
    if pkgs.exists():
        roots += [("claude-desktop", p / "LocalCache" / "Roaming" / "Claude") for p in pkgs.glob("Claude_*")]
        roots += [("codex", p / "LocalCache" / "Roaming" / "Codex") for p in pkgs.glob("OpenAI.Codex*")]
    return roots


def _macos_roots(home: Path) -> list[tuple[str, Path]]:
    appsup = home / "Library" / "Application Support"
    return [
        ("antigravity-ide", appsup / "Antigravity"),
        ("claude-desktop", appsup / "Claude"),
        ("codex", appsup / "Codex"),
        ("codex", appsup / "com.openai.chat"),
    ]


def _linux_roots(home: Path) -> list[tuple[str, Path]]:
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config"))
    return [
        ("antigravity-ide", xdg / "Antigravity"),
        ("antigravity-ide", xdg / "antigravity"),
        ("claude-desktop", xdg / "Claude"),
        ("claude-desktop", xdg / "claude"),
        ("codex", xdg / "codex"),
        ("codex", xdg / "openai"),
    ]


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
        return roots + _sandbox_roots(home)
    if plat == "win32":
        return roots + _windows_roots(home)
    return roots + (_macos_roots(home) if plat == "darwin" else _linux_roots(home))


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


def _add_new(found: list[DiscoveredItem], seen_ids: set[str], it: DiscoveredItem) -> None:
    """Keep an item only the first time its id is seen."""
    if it.id not in seen_ids:
        seen_ids.add(it.id)
        found.append(it)


def _mcp_label(srv_cfg: Any) -> str:
    if not isinstance(srv_cfg, dict):
        return "MCP server"
    cmd_val = srv_cfg.get("command") or srv_cfg.get("url") or ""
    return Path(str(cmd_val)).name if cmd_val else "MCP server"


def _mcp_item(agent: str, cfg_path: Path, status: str, srv_name: str, srv_cfg: Any) -> DiscoveredItem:
    return _make_item(
        agent=agent,
        kind="plugin",
        name=f"mcp:{srv_name}",
        status=status,
        path=f"{cfg_path}::mcpServers.{srv_name}",
        config_path=str(cfg_path),
        description=f"MCP Server ({_mcp_label(srv_cfg)})",
        size_bytes=512,
        startup_tok=350,
        removable=True,
        item_type="mcp_entry",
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
            found.append(_mcp_item(agent, cfg_path, status, srv_name, srv_cfg))
    return found


def _codex_native_plugins(codex_root: Path, toml_path: Path, plugins_tbl: Any, native_keys: set[str],
                          seen_ids: set[str], found: list[DiscoveredItem]) -> None:
    """Plugins registered in the [plugins] table of config.toml (removed through the Codex command)."""
    if not isinstance(plugins_tbl, dict):
        return
    for pkey, pval in plugins_tbl.items():
        if not isinstance(pval, dict) or not native_name(pkey, qualified=True):
            continue
        name, marketplace = pkey.split("@")
        cache = codex_root / "plugins" / "cache" / marketplace / name
        size, tokens, hooks, scripts, _ = _measure_item(cache, "plugin") if cache.is_dir() else (0, 80, [], [], "")
        it = _make_item(
            agent="codex", kind="plugin", name=pkey,
            status="enabled" if pval.get("enabled", True) else "disabled",
            path=f"{toml_path}::plugins.{pkey}", config_path=str(toml_path),
            description="Registered Codex plugin. Removal runs the Codex plugin command.",
            hooks=hooks, scripts=scripts, size_bytes=size, startup_tok=tokens,
            item_type="native_plugin",
        )
        native_keys.add(pkey)
        _add_new(found, seen_ids, it)


def _codex_mcp_servers(toml_path: Path, mcp_tbl: Any, seen_ids: set[str], found: list[DiscoveredItem]) -> None:
    if not isinstance(mcp_tbl, dict):
        return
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
        _add_new(found, seen_ids, it)


def _codex_app_connectors(toml_path: Path, apps_tbl: Any, seen_ids: set[str], found: list[DiscoveredItem]) -> None:
    if not isinstance(apps_tbl, dict):
        return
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
        _add_new(found, seen_ids, it)


def _codex_config_items(codex_root: Path, toml_path: Path, seen_ids: set[str],
                        found: list[DiscoveredItem]) -> set[str]:
    """Parse config.toml for enabled/disabled plugins, MCP servers and ChatGPT connectors; -> the native plugin keys.
    A file that cannot be parsed ends the reading, and what was found before stays."""
    native_keys: set[str] = set()
    if not toml_path.exists():
        return native_keys
    try:
        import tomllib

        tdata = tomllib.loads(toml_path.read_text(encoding="utf-8", errors="ignore"))
        _codex_native_plugins(codex_root, toml_path, tdata.get("plugins"), native_keys, seen_ids, found)
        _codex_mcp_servers(toml_path, tdata.get("mcp_servers"), seen_ids, found)
        _codex_app_connectors(toml_path, tdata.get("apps"), seen_ids, found)
    except Exception:
        pass
    return native_keys


def _marker_status(folder: Path) -> str:
    """enabled, unless PSUA left a .psua_disabled or .psua_paused marker in the folder."""
    if (folder / ".psua_disabled").exists():
        return "disabled"
    return "paused" if (folder / ".psua_paused").exists() else "enabled"


def _codex_cache_dirs(cache_root: Path, native_keys: set[str]) -> list[tuple[Path, Path]]:
    """(marketplace folder, plugin folder) of every cached plugin that config.toml does not already register."""
    pairs: list[tuple[Path, Path]] = []
    for mp_dir in sorted(cache_root.iterdir()):
        if not mp_dir.is_dir():
            continue
        for pdir in sorted(mp_dir.iterdir()):
            if pdir.is_dir() and not pdir.name.startswith(".") and f"{pdir.name}@{mp_dir.name}" not in native_keys:
                pairs.append((mp_dir, pdir))
    return pairs


def _codex_cache_items(codex_root: Path, toml_path: Path, native_keys: set[str], seen_ids: set[str],
                       seen_paths: set[str], found: list[DiscoveredItem]) -> None:
    """Plugins cached under ~/.codex/plugins/cache/<marketplace>/<plugin_name>."""
    cache_root = codex_root / "plugins" / "cache"
    if not cache_root.exists():
        return
    for mp_dir, pdir in _codex_cache_dirs(cache_root, native_keys):
        norm = str(pdir.resolve()).lower()
        if norm in seen_paths:
            continue
        seen_paths.add(norm)
        size_b, startup_tok, hooks, scripts, _ = _measure_item(pdir, "plugin")
        it = _make_item(
            agent="codex",
            kind="plugin",
            name=pdir.name,
            status=_marker_status(pdir),
            path=str(pdir),
            config_path=str(toml_path) if toml_path.exists() else "",
            description=f"Codex marketplace cache ({mp_dir.name}). Manage the installed plugin in Codex.",
            hooks=hooks,
            scripts=scripts,
            size_bytes=size_b,
            startup_tok=startup_tok,
            removable=False,
            item_type="managed_plugin",
        )
        _add_new(found, seen_ids, it)


def _codex_system_skills(codex_root: Path, seen_ids: set[str], seen_paths: set[str],
                         found: list[DiscoveredItem]) -> None:
    """Built-in Codex skills under ~/.codex/skills/.system/*."""
    sys_skills = codex_root / "skills" / ".system"
    if not sys_skills.exists():
        return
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
        _add_new(found, seen_ids, it)


def _scan_codex_special(codex_root: Path, seen_ids: set[str], seen_paths: set[str]) -> list[DiscoveredItem]:
    """Discover Codex / ChatGPT plugins from config.toml, plugins/cache/*/*, and skills/.system/*."""
    found: list[DiscoveredItem] = []
    if not codex_root.exists():
        return found
    toml_path = codex_root / "config.toml"
    native_keys = _codex_config_items(codex_root, toml_path, seen_ids, found)
    _codex_cache_items(codex_root, toml_path, native_keys, seen_ids, seen_paths, found)
    _codex_system_skills(codex_root, seen_ids, seen_paths, found)
    return found


def _claude_native(pkey: str, installs: list) -> bool:
    """A Claude Code plugin PSUA may remove: one install in the user scope, with a path."""
    return bool(native_name(pkey, qualified=True)) and sum(
        row.get("scope") == "user" and isinstance(row.get("installPath"), str)
        for row in installs if isinstance(row, dict)
    ) == 1


def _scan_claude_special(home: Path, seen_ids: set[str]) -> list[DiscoveredItem]:
    """Read the Claude Code registration inventory and local MCP entries."""
    found: list[DiscoveredItem] = []
    found.extend(_scan_mcp_servers_from_json("claude-code", home / ".claude.json", seen_ids))
    registry = home / ".claude" / "plugins" / "installed_plugins.json"
    inventory = _safe_read_json(registry)
    plugins = inventory.get("plugins") if isinstance(inventory, dict) else None
    if not isinstance(plugins, dict):
        return found
    for pkey, installs in sorted(plugins.items()):
        if not isinstance(installs, list) or not installs:
            continue
        native = _claude_native(pkey, installs)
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
        _add_new(found, seen_ids, it)
    return found


class _Scan:
    """What one agent folder scan shares: who it is, where it sits, what PSUA's own marks say, what was seen."""

    def __init__(self, agent: str, base: Path, home: Path, seen_ids: set[str], seen_paths: set[str]) -> None:
        self.agent, self.base, self.home = agent, base, home
        self.label = AGENT_LABELS.get(agent, agent)
        self.seen_ids, self.seen_paths = seen_ids, seen_paths
        self.disabled_set: set[str] = set()
        self.paused_set: set[str] = set()
        self.cfg_file = ""


def _check_progress(progress: ProgressCallback | None, label: str, detail: str, t0: float, done: int, total: int) -> None:
    """Tell the caller where the scan is; a False answer (the person pressed Esc) ends it."""
    if progress and progress(label, detail, time.monotonic() - t0, done, total) is False:
        raise ScanAborted()


def _listed(data: dict[str, Any], keys: tuple[str, ...]) -> set[str]:
    """Lower-cased names a settings file lists under any of these keys."""
    return {str(x).lower() for k in keys if isinstance(data.get(k), list) for x in data[k]}


def _read_marks(scan: _Scan) -> None:
    """Which items the agent's own settings file lists as disabled or paused; remembers the file's path."""
    for cand in (scan.base / "config.json", scan.base / "settings.json", scan.base / "claude_desktop_config.json"):
        if not cand.exists():
            continue
        scan.cfg_file = str(cand)
        data = _safe_read_json(cand)
        if isinstance(data, dict):
            scan.disabled_set |= _listed(data, ("disabledPlugins", "disabled_plugins", "disabledSkills"))
            scan.paused_set |= _listed(data, ("pausedPlugins", "paused_plugins"))


def _artifact_apps(scan: _Scan) -> list[DiscoveredItem]:
    """Apps listed in Claude Desktop's artifact-apps-installed file."""
    art_apps = scan.base / "artifact-apps-installed-win32.json"
    if scan.agent != "claude-desktop" or not art_apps.exists():
        return []
    adata = _safe_read_json(art_apps)
    if not (isinstance(adata, dict) and isinstance(adata.get("apps"), list)):
        return []
    found: list[DiscoveredItem] = []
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
            _add_new(found, scan.seen_ids, it)
    return found


def _scan_targets(base: Path) -> list[tuple[str, Path, bool]]:
    return [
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


def _skip_entry(entry: Path) -> bool:
    """Files and folders that are not a plugin or a skill (caches, stores, settings files, hidden names)."""
    if entry.name.startswith(".") and entry.name not in (".psua_disabled", ".psua_paused"):
        return True
    if entry.name in ("cache", "store", "marketplaces", "synced", "node_modules") or entry.name in _NON_PLUGIN_FILES:
        return True
    return entry.is_file() and entry.suffix.lower() not in (".md", ".skill", ".plugin")


def _claim(scan: _Scan, kind: str, entry: Path) -> bool:
    """True the first time this folder and this id are met; later meetings are the same item again."""
    norm = str(entry.resolve()).lower()
    if norm in scan.seen_paths:
        return False
    scan.seen_paths.add(norm)
    item_id = f"{scan.agent}:{kind}:{entry.name}"
    if item_id in scan.seen_ids:
        return False
    scan.seen_ids.add(item_id)
    return True


def _is_native(scan: _Scan, kind: str, folder: Path, entry: Path) -> bool:
    """A shared-profile Antigravity plugin, removed through the Antigravity command."""
    return bool(
        scan.agent == "antigravity-ide"
        and kind == "plugin"
        and folder == scan.home / ".gemini" / "config" / "plugins"
        and entry.is_dir()
        and native_name(entry.name, qualified=False)
    )


def _is_managed(scan: _Scan, kind: str, native: bool, folder: Path) -> bool:
    """An item its own program installs and removes (plugin data, extensions)."""
    if kind != "plugin" or native:
        return False
    return folder.name in ("plugin_data", "Claude Extensions", "extensions") or (
        scan.agent == "antigravity-ide" and folder == scan.home / ".gemini" / "config" / "plugins")


def _entry_description(scan: _Scan, kind: str, desc: str, native: bool, managed: bool) -> str | None:
    """The line shown for an item; None when the item is not shown (a plugin in the shared .agents folder)."""
    if managed:
        desc = f"Provider-managed installation or data. Manage plugins in {scan.label}."
    if native:
        desc = "Antigravity shared-profile plugin. Removal runs the Antigravity CLI."
    if scan.base != scan.home / ".agents":
        return desc
    if kind != "skill":
        return None
    return f"Shared Agent Skill. Removing it affects providers using this folder. {desc}".strip()


def _entry_item(scan: _Scan, kind: str, folder: Path, is_builtin: bool, entry: Path) -> DiscoveredItem | None:
    size_b, startup_tok, hooks, scripts, desc = _measure_item(entry, kind)
    status = _detect_status(entry, scan.disabled_set, scan.paused_set, builtin=is_builtin)
    native = _is_native(scan, kind, folder, entry)
    managed = _is_managed(scan, kind, native, folder)
    desc = _entry_description(scan, kind, desc, native, managed)
    if desc is None:
        return None
    is_junction = getattr(entry, "is_junction", lambda: False)()
    return _make_item(
        agent=scan.agent,
        kind=kind,
        name=entry.name,
        status=status,
        path=str(entry),
        config_path=scan.cfg_file,
        description=desc,
        hooks=hooks,
        scripts=scripts,
        size_bytes=size_b,
        startup_tok=startup_tok,
        removable=not (is_builtin or managed or entry.is_symlink() or is_junction),
        item_type="native_plugin" if native else "managed_plugin" if managed else "folder",
    )


def _scan_folders(scan: _Scan) -> list[DiscoveredItem]:
    """The plugin and skill folders of one agent folder."""
    items: list[DiscoveredItem] = []
    for kind, folder, is_builtin in _scan_targets(scan.base):
        if not folder.exists() or not folder.is_dir():
            continue
        for entry in sorted(folder.iterdir()):
            if _skip_entry(entry) or not _claim(scan, kind, entry):
                continue
            it = _entry_item(scan, kind, folder, is_builtin, entry)
            if it is not None:
                items.append(it)
    return items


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
        _check_progress(progress, label, f"Checking {label} folders", t0, idx, total_steps)
        if not base.exists():
            continue
        scan = _Scan(agent, base, home, seen_ids, seen_paths)
        _read_marks(scan)
        for mcp_cand in (base / mcp_cfg_name, base / "claude_desktop_config.json"):
            items.extend(_scan_mcp_servers_from_json(agent, mcp_cand, seen_ids))
        items.extend(_artifact_apps(scan))
        items.extend(_scan_folders(scan))

    # Codex & Claude Code special locations
    _check_progress(progress, "Codex / ChatGPT", "Checking Codex config & plugin cache", t0, total_steps - 1, total_steps)
    items.extend(_scan_codex_special(home / ".codex", seen_ids, seen_paths))
    _check_progress(progress, "Claude Code", "Checking Claude Code registered modules", t0, total_steps, total_steps)
    items.extend(_scan_claude_special(home, seen_ids))

    # Sort user-manageable ENABLED items first, then disabled/paused, and locked BUILTIN items last!
    status_rank = {"enabled": 0, "paused": 1, "disabled": 2, "builtin": 3}
    items.sort(key=lambda x: (status_rank.get(x.status, 9), x.agent, x.name.lower()))
    return items
