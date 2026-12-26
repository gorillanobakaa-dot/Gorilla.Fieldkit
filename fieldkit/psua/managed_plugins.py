"""Scoped uninstall through installed provider CLIs."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from fieldkit import proc as fkproc
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .discovery import DiscoveredItem

_NAME = r"[A-Za-z0-9][A-Za-z0-9._-]*"


class ProviderError(Exception):
    """A native uninstall could not be verified."""


def native_name(name: str, *, qualified: bool) -> bool:
    pattern = f"{_NAME}@{_NAME}" if qualified else _NAME
    return bool(re.fullmatch(pattern, name))


def _native_environment(home: Path, isolated: bool) -> dict[str, str]:
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC"}
    env = {key: value for key, value in os.environ.items() if not isolated or key.upper() in allowed}
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        CODEX_HOME=str(home / ".codex"),
        CLAUDE_CONFIG_DIR=str(home / ".claude"),
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
    )
    if isolated:
        env.update(
            APPDATA=str(home / "AppData" / "Roaming"),
            LOCALAPPDATA=str(home / "AppData" / "Local"),
            XDG_CONFIG_HOME=str(home / ".config"),
            XDG_DATA_HOME=str(home / ".local" / "share"),
            XDG_CACHE_HOME=str(home / ".cache"),
            TEMP=str(home),
            TMP=str(home),
            TMPDIR=str(home),
        )
    return env


def _run(tool: str, args: list[str], home: Path, env: dict[str, str]) -> str:
    executable = shutil.which(tool)
    if not executable:
        raise ProviderError(f"{tool} is not available on PATH.")
    result = fkproc.run(
        [executable, *args],
        cwd=home,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise ProviderError(f"{tool} exited with status {result.returncode}. Removal was not verified.")
    return result.stdout


def _inventory(tool: str, home: Path, env: dict[str, str]) -> list[dict[str, Any]]:
    data = json.loads(_run(tool, ["plugin", "list", "--json"], home, env))
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ProviderError(f"{tool} returned an unexpected plugin inventory.")
    return data


def _scope_path(path: Path, home: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(home) or resolved != path:
        raise ProviderError("The provider path leaves the selected profile or points through a link.")
    return resolved


def _codex_registered(path: Path, name: str, section: str = "plugins") -> bool:
    if not path.is_file():
        return False
    try:
        import tomllib
    except ImportError as exc:
        raise ProviderError("Verifying the Codex plugin registry requires Python 3.11 or newer.") from exc
    with path.open("rb") as file:
        config = tomllib.load(file)
    entries = config.get(section, {})
    if not isinstance(entries, dict):
        raise ProviderError("The Codex registry does not contain a valid table.")
    return name in entries


def _remove_codex_mcp(item: DiscoveredItem, path: Path, home: Path, env: dict[str, str]) -> str:
    name = item.name.removeprefix("mcp:")
    if Path(item.config_path) != path or not _codex_registered(path, name, "mcp_servers"):
        raise ProviderError("This MCP server is no longer registered in the selected Codex profile.")
    _run("codex", ["mcp", "remove", name], home, env)
    if _codex_registered(path, name, "mcp_servers"):
        raise ProviderError("Codex still lists the selected MCP server.")
    return "codex"


def _remove_codex(item: DiscoveredItem, home: Path, env: dict[str, str]) -> str:
    path = _scope_path(home / ".codex" / "config.toml", home)
    if item.name.startswith("mcp:"):
        return _remove_codex_mcp(item, path, home, env)
    name, marketplace = item.name.split("@")
    cache = _scope_path(home / ".codex" / "plugins" / "cache" / marketplace / name, home)
    if Path(item.config_path) != path or not _codex_registered(path, item.name):
        raise ProviderError("This plugin is no longer registered in the selected Codex profile.")
    reply = json.loads(_run("codex", ["plugin", "remove", item.name, "--json"], home, env))
    if (
        not isinstance(reply, dict)
        or reply.get("pluginId") != item.name
        or _codex_registered(path, item.name)
        or cache.exists()
    ):
        raise ProviderError("Codex did not confirm removal of the selected registration and cache.")
    return "codex"


def _remove_claude(item: DiscoveredItem, home: Path, env: dict[str, str]) -> str:
    registry = _scope_path(home / ".claude" / "plugins" / "installed_plugins.json", home)
    if Path(item.config_path) != registry:
        raise ProviderError("The selected Claude Code registry is outside this profile.")

    def installed(row: dict[str, Any]) -> bool:
        return row.get("id") == item.name and row.get("scope") == "user"

    matches = [row for row in _inventory("claude", home, env) if installed(row)]
    if len(matches) != 1 or not isinstance(matches[0].get("installPath"), str):
        raise ProviderError("Could not identify one user-scope Claude Code installation.")
    _scope_path(Path(matches[0]["installPath"]), home)
    reply = json.loads(_run(
        "claude", ["plugin", "uninstall", item.name, "--scope", "user", "--keep-data", "--json"], home, env,
    ))
    if not isinstance(reply, dict) or any(installed(row) for row in _inventory("claude", home, env)):
        raise ProviderError("Claude Code still lists this plugin in user scope.")
    return "claude"


def _remove_antigravity(item: DiscoveredItem, home: Path, env: dict[str, str]) -> str:
    path = _scope_path(home / ".gemini" / "config" / "plugins" / item.name, home)
    if Path(item.path) != path or not path.is_dir():
        raise ProviderError("The selected Antigravity plugin is outside this profile.")

    def selected(row: dict[str, Any]) -> bool:
        return row.get("name") == item.name and Path(str(row.get("path", ""))).resolve() == path

    if sum(selected(row) for row in _inventory("agy", home, env)) != 1:
        raise ProviderError("Antigravity did not report this exact installation in the selected profile.")
    _run("agy", ["plugin", "uninstall", item.name], home, env)
    if path.exists() or any(selected(row) for row in _inventory("agy", home, env)):
        raise ProviderError("Antigravity still lists the selected plugin or its folder is still present.")
    return "agy"


_PROVIDERS = {
    "codex": _remove_codex,
    "claude-code": _remove_claude,
    "antigravity-ide": _remove_antigravity,
}


def uninstall(item: DiscoveredItem, home: Path, *, isolated: bool) -> dict[str, Any]:
    record = {"id": item.id, "name": item.name, "item_type": item.item_type, "undo_available": False}
    codex_mcp = item.agent == "codex" and item.name.startswith("mcp:")
    identity = item.name.removeprefix("mcp:") if codex_mcp else item.name
    if item.agent not in _PROVIDERS or not native_name(
        identity, qualified=item.agent != "antigravity-ide" and not codex_mcp,
    ):
        return {**record, "ok": False, "message": "The provider or exact plugin identity is unsupported."}
    try:
        tool = _PROVIDERS[item.agent](item, home, _native_environment(home, isolated))
    except ProviderError as exc:
        return {**record, "ok": False, "message": str(exc)}
    except (OSError, ValueError, TypeError):
        return {**record, "ok": False, "message": "Could not read the provider's result or verify its inventory."}
    return {**record, "ok": True, "native_provider": tool, "message": "Provider uninstall verified."}
