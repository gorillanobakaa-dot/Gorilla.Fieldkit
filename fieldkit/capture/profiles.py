"""Unified AI profile cleaner engine, shared with Fieldkit's clean slate.

Loads per-app targets from profiles.yaml (10 apps: claude, kiro, gorilla-opencode,
copilot, bob, qwen, gemini, opencode, antigravity, codex) and shares protection
rules, age parsing, and Trash recycling with fieldkit.capture.cleanslate and
fieldkit.capture.retention.
"""
from __future__ import annotations

from fieldkit import asking
import argparse
from contextlib import contextmanager
import ctypes
from dataclasses import dataclass
from datetime import datetime, timezone
import errno
from fnmatch import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from uuid import uuid4


from .. import proc as fkproc
from ..aiclean import catalog
from . import cleanslate, retention, store as st
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).resolve().parent
PROFILES_YAML = HERE / "profiles.yaml"

UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
TRIO = ("", "-wal", "-shm", "-journal")
PREFIX = ".ai-cleaner-"
SQLITE_COMPANIONS = ("-wal", "-shm", "-journal")

PROTECTED = frozenset({
    ".git", ".svn", ".hg", ".ssh", ".gnupg", ".aws", ".env", "node_modules",
    "credentials", "keychains", "auth", "auth.json", "settings.json",
    "config.json", "config.toml", "mcp.json", "local state", "login data",
    "cookies", "preferences", "workspace-trust.json", "settings.local.json",
    "mcp-secrets", "mcp-oauth-config", ".npmrc", ".netrc", ".pypirc",
    ".git-credentials", "id_rsa", "id_ed25519",
    ".cargo", ".rustup", ".nvm", ".venv",
})
CREDENTIAL_NAME = re.compile(
    r"(?:^|[._-])(?:api[_-]?key|access[_-]?token|refresh[_-]?token|credential[s]?|"
    r"oauth|secrets?|password[s]?|keychain)(?:[._-]|$)|\.(?:pem|pfx|p12|key)$",
    re.I,
)
INSTALL_NAMES = {"current", "bin", "extensions", "node_modules", "plugins"}

DURATION_UNITS = {
    **dict.fromkeys(("s", "sec", "secs", "second", "seconds"), 1),
    **dict.fromkeys(("m", "min", "mins", "minute", "minutes"), 60),
    **dict.fromkeys(("h", "hr", "hrs", "hour", "hours"), 3600),
    **dict.fromkeys(("d", "day", "days"), 86400),
    **dict.fromkeys(("w", "wk", "wks", "week", "weeks"), 604800),
}
MONTHS = {"mo", "mos", "month", "months"}
YEARS = {"y", "yr", "yrs", "year", "years"}

COMMANDS = {
    ("clean", "slate"): "--clean-slate",
    ("clear", "slate"): "--clean-slate",
    ("clean", "up"): "--clean-slate",
    ("clean-slate",): "--clean-slate",
    ("cleanslate",): "--clean-slate",
    ("clean",): "--clean-slate",
    ("clear",): "--clean-slate",
    ("cleanup",): "--clean-slate",
    ("trash", "now"): "--clean-slate",
    ("recycle", "now"): "--clean-slate",
    ("trash",): "--clean-slate",
    ("recycle",): "--clean-slate",
    ("preview",): "--preview",
    ("plan",): "--preview",
    ("dry-run",): "--preview",
    ("show", "targets"): "--show-targets",
    ("targets",): "--show-targets",
    ("paths",): "--show-targets",
    ("help",): "--help",
    ("?",): "--help",
}
AGE_ACTIONS = {"--clean-slate", "--clean-now", "--trash-now", "--preview", "--dry-run", "-n", "--apply", "-a"}

TERMINAL_ROWS = 12
REPORT_ROWS = 40

ELEVATED_PROFILE = None
PROFILE_ENV = (
    "APPDATA", "LOCALAPPDATA", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_TMPDIR",
    "CODEX_HOME", "COPILOT_HOME", "FIELDKIT_OPENCODE_DATA_DIR", "GEMINI_CLI_HOME",
    "KIRO_HOME", "KIRO_RUNTIME_DIR", "OPENCODE_DB", "QWEN_HOME", "QWEN_RUNTIME_DIR",
    "QWEN_CONVERSATIONS_DIR", "QWEN_SERVE_SESSION_ATTACHMENTS_ROOT",
    "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "XDG_STATE_HOME",
)


@dataclass(frozen=True)
class Root:
    label: str
    path: Path


@dataclass(frozen=True)
class Rule:
    root: str
    pattern: str
    group: str
    description: str
    leaf: str = ""
    exclude: tuple[str, ...] = ()


@dataclass(frozen=True)
class Item:
    root: Path
    path: Path
    group: str
    detail: str
    fingerprint: str
    size: int
    newest: int
    files: int
    folders: int


class Retained(ValueError):
    """An inspectable object deliberately excluded from a move."""


def load_spec():
    return load_yaml(PROFILES_YAML.read_text(encoding="utf-8")) or {}


def profile_names():
    return sorted(load_spec().get("profiles", {}).keys())


def resolve_profile(name: str) -> str | None:
    key = (name or "").strip().lower()
    if not key:
        return None
    spec = load_spec().get("profiles", {})
    if key in spec:
        return key
    for pid, cfg in spec.items():
        if key in [a.lower() for a in cfg.get("aliases", [])]:
            return pid
    return None


def profile_home():
    return Path(ELEVATED_PROFILE["home"]) if ELEVATED_PROFILE else Path.home()


def profile_temp():
    return ELEVATED_PROFILE["temp"] if ELEVATED_PROFILE else tempfile.gettempdir()


def profile_env(name):
    if ELEVATED_PROFILE and name in PROFILE_ENV:
        return ELEVATED_PROFILE["env"].get(name)
    return os.environ.get(name)


def absolute(value: str | Path) -> Path:
    value = os.fspath(value)
    if ELEVATED_PROFILE and (value == "~" or value.startswith(("~/", "~" + os.sep))):
        return Path(os.path.abspath(profile_home() / value[2:]))
    return Path(os.path.abspath(os.path.expanduser(value)))


def env(name, fallback):
    value = profile_env(name)
    return absolute(value) if value else fallback


def link(info: os.stat_result) -> bool:
    return retention.link(info)


def _keep_tokens():
    """Universal protection tokens shared from keep.yaml (excluding scratch-only session/db exclusions)."""
    skip = {"/sessions/", "/archived_sessions/", "/session-index/", "/chats/", "/checkpoints/",
            "/transcripts/", "/transcript.jsonl/", ".db/", ".sqlite/", ".db-wal/", ".db-shm/", "auth", "token"}
    return [tok for tok in cleanslate.keep_list() if tok not in skip]


def _protected_roots():
    """Protected roots shared from cleanslate (never allow cleaning inside Documents/Scripts, Fieldkit, capture)."""
    live = st.capture_dir().absolute()
    return [
        cleanslate._expand("~/Documents/Scripts"),
        live,
        live.parent / "capture-archive",
        HERE.parents[1],
    ]


def protected(name: str) -> bool:
    low = name.casefold()
    return (
        low in PROTECTED
        or low.startswith((PREFIX, ".env.", "config.json.", "settings.json."))
        or bool(CREDENTIAL_NAME.search(low))
    )


def _path_in_keep(path: Path, root: Path) -> bool:
    """Check shared keep.yaml universal protections on path below root."""
    rel = str(path).replace("\\", "/").lower()
    base = str(root).replace("\\", "/").lower().rstrip("/")
    if base and rel.startswith(base + "/"):
        rel = rel[len(base):]
    rel = "/" + rel.strip("/") + "/"
    return any(tok in rel for tok in _keep_tokens())


def folder_chain(path: Path) -> os.stat_result:
    """Validate every ancestor before looking through it."""
    for parent in (*reversed(path.parents), path):
        info = parent.lstat()
        if link(info) or not stat.S_ISDIR(info.st_mode):
            raise Retained(f"directory chain contains a link or non-directory: {parent}")
    return info


def owner_allowed(path, info):
    if os.name == "nt":
        return True
    if not ELEVATED_PROFILE:
        return info.st_uid == os.getuid()
    uid = ELEVATED_PROFILE["uid"]
    return info.st_uid == uid or (info.st_uid == 0 and path.is_relative_to(profile_home()))


def own_new_fd(fd):
    if ELEVATED_PROFILE and os.name != "nt":
        os.fchown(fd, ELEVATED_PROFILE["uid"], ELEVATED_PROFILE["gid"])


def validate_root(path: Path) -> os.stat_result:
    home = absolute(profile_home())
    if path == home or path in home.parents or path == Path(path.anchor):
        raise ValueError(f"root is too broad: {path}")
    info = folder_chain(path)
    if os.name == "nt" and ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
        raise Retained(f"root is not on a local volume: {path}")
    if any(retention.within(path, p) for p in _protected_roots()):
        raise Retained(f"root is inside a Fieldkit protected area: {path}")
    if any(protected(part) or part.casefold() in INSTALL_NAMES for part in path.parts[1:]):
        raise Retained(f"root crosses a protected area: {path}")
    if not owner_allowed(path, info):
        raise Retained(f"root belongs to another user: {path}")
    if any(os.path.lexists(p / ".git") for p in (path, *path.parents)):
        raise Retained(f"root is in a Git checkout: {path}")
    return info


def named_children(base: Path, regex: str) -> list[Path]:
    try:
        folder_chain(base)
        return [child for child in sorted(base.iterdir()) if re.fullmatch(regex, child.name, re.I)]
    except (OSError, ValueError):
        return []


def windows_installs(app_name_pattern: str, packages: bool = False) -> list[str]:
    if os.name != "nt":
        return []
    import winreg

    results = []
    uninstall = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, uninstall, 0, winreg.KEY_READ | view) as key:
                    for index in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            with winreg.OpenKey(key, winreg.EnumKey(key, index)) as app:
                                name = winreg.QueryValueEx(app, "DisplayName")[0]
                                if not re.fullmatch(app_name_pattern, name, re.IGNORECASE):
                                    continue
                                path = absolute(winreg.ExpandEnvironmentStrings(
                                    winreg.QueryValueEx(app, "InstallLocation")[0]))
                                if path.is_dir():
                                    results.append(str(path))
                        except (OSError, TypeError):
                            continue
            except OSError:
                continue
    if packages and (powershell := shutil.which("powershell.exe")):
        script = ("[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new();"
                  "@(Get-AppxPackage | Select-Object Name,InstallLocation)|ConvertTo-Json -Compress")
        try:
            proc = fkproc.run([powershell, "-NoProfile", "-NonInteractive", "-Command", script],
                              capture_output=True, check=True, timeout=15, text=True, encoding="utf-8")
            rows = json.loads(proc.stdout)
            if isinstance(rows, dict):
                rows = [rows]
            for row in rows or []:
                parts = re.split(r"[.]", row["Name"])
                if any(re.fullmatch(app_name_pattern, part, re.IGNORECASE) for part in parts):
                    if row["InstallLocation"]:
                        results.append(row["InstallLocation"])
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            pass
    return results


def _os_matches(wanted: str | None) -> bool:
    if not wanted:
        return True
    if wanted == "nt":
        return os.name == "nt"
    if wanted == "posix":
        return os.name != "nt"
    return sys.platform == wanted


# The catalog's path tokens -> the names the profile rows use
CATALOG_TOKENS = {"HOME": "home", "LOCAL": "local", "APPDATA": "roaming", "LIB": "library", "TEMP": "temp",
                  "XCFG": "config", "XDATA": "data", "XCACHE": "cache", "XSTATE": "state"}


def check_sources(profile, roots):
    """Every root takes its folder from the AI catalog or says why it cannot: no second list of AI tool folders."""
    for rdef in roots:
        if bool(rdef.get("catalog")) == bool(rdef.get("own")):
            raise ValueError(f"profiles.yaml: root {rdef.get('label')!r} of {profile} needs either `catalog: PROVIDER/NAME` "
                             "(fieldkit/aiclean/catalog.py) or `own: WHY`")


def catalog_path(ref: str, places: dict) -> Path:
    """The folder the AI catalog names `ref` on this system. An unknown name stops the clean-up."""
    system = "w" if os.name == "nt" else "m" if sys.platform == "darwin" else "l"
    template = catalog.place(ref, system)
    try:
        return absolute(template.format(**{token: places[name] for token, name in CATALOG_TOKENS.items()}))
    except KeyError as exc:
        raise ValueError(f"AI catalog: {ref!r} uses {exc}, a place the cleaner does not know") from None


def discover(profile: str, *, include_installations: bool = False):
    """Expand the roots (folders from the AI catalog), and the rules, notes and installations of profiles.yaml."""
    spec = load_spec()
    electron_cache = tuple(spec.get("electron_cache", []))
    cfg = spec["profiles"][profile]
    check_sources(profile, cfg.get("roots", []))

    home = profile_home().resolve()
    vars_map = {
        "home": str(home),
        "docs": str(home / "Documents"),
        "local": str(env("LOCALAPPDATA", home / "AppData" / "Local")),
        "roaming": str(env("APPDATA", home / "AppData" / "Roaming")),
        "config": str(env("XDG_CONFIG_HOME", home / ".config")),
        "data": str(env("XDG_DATA_HOME", home / ".local" / "share")),
        "state": str(env("XDG_STATE_HOME", home / ".local" / "state")),
        "cache": str(env("XDG_CACHE_HOME", home / ".cache")),
        "runtime": str(env("XDG_RUNTIME_DIR", Path(profile_temp()).resolve())),
        "library": str(home / "Library"),
        "temp": str(Path(profile_temp()).resolve()),
    }

    def fmt(template: str) -> Path:
        return absolute(template.format(**vars_map))

    def located(rdef: dict, field: str) -> Path:
        return catalog_path(rdef["catalog"], vars_map) if "catalog" in rdef else fmt(rdef[field])

    roots: list[Root] = []
    rules: list[Rule] = []
    mapped: list[dict] = []
    tagged: dict[str, list[tuple[str, Path]]] = {}
    root_paths: dict[str, Path] = {}
    installs = windows_installs(cfg["app_name_pattern"], include_installations) if os.name == "nt" else []

    def add(label: str, path: Path, tag: str | None = None):
        p = absolute(path)
        roots.append(Root(label, p))
        root_paths[label] = p
        vars_map.setdefault(label, str(p))
        if tag:
            tagged.setdefault(tag, []).append((label, p))
        return label

    def select(label: str, group: str, description: str, *patterns: str, leaf: str = "", exclude: tuple[str, ...] = ()):
        leaf_rx = leaf.replace("{UUID}", UUID) if leaf else ""
        rules.extend(Rule(label, pat, group, description, leaf_rx, exclude) for pat in patterns)

    def note(path: Path | str, description: str):
        mapped.append({"path": str(path), "description": description})

    def add_desktop(refs: list[str], tag: str | None):
        for i, ref in enumerate(refs, 1):
            label = f"desktop{i}"
            directory = catalog_path(ref, vars_map)
            add(label, directory, tag=tag)
            select(label, "cache", "Desktop browser caches and logs", *electron_cache)
            note(directory / "User" / "globalStorage", "Shared IDE extension settings and databases")
            note(directory / "User" / "workspaceStorage", "Mixed IDE workspace and extension state")
            note(directory / "Local Storage", "Authentication and application state")
            note(directory / "IndexedDB", "Mixed application databases")
            note(directory / "Partitions", "Embedded browser sessions and credentials")

    for rdef in cfg.get("roots", []):
        if not _os_matches(rdef.get("os")):
            continue
        kind = rdef.get("kind", "dir")
        tag = rdef.get("tag")
        if kind == "desktop":
            add_desktop(rdef["catalog"], tag)
        elif kind == "temp_roots":
            t_set = {Path(vars_map["temp"])}
            if rdef.get("include_win_local_temp") and os.name == "nt":
                t_set.add(Path(vars_map["local"]) / "Temp")
            if rdef.get("env") and (custom := profile_env(rdef["env"])):
                t_set.add(absolute(custom))
            for idx, troot in enumerate(sorted(t_set), 1):
                add(f"temp{idx}", troot, tag=tag or "temp")
        elif kind == "named_children":
            base = located(rdef, "base")
            for idx, folder in enumerate(named_children(base, rdef["regex"]), 1):
                lbl = add(f"{rdef['label']}{idx}", folder, tag=tag)
                if rdef.get("electron_cache"):
                    select(lbl, "cache", rdef.get("electron_desc", "Desktop cache and logs"), *electron_cache)
        elif kind == "win_packages":
            base = fmt(rdef["base"])
            for idx, folder in enumerate(named_children(base, rdef["regex"]), 1):
                add(f"package-temp{idx}", folder / "TempState")
                select(f"package-temp{idx}", "cache", "Windows package temporary data", "*")
                lbl = add(f"package-ac-temp{idx}", folder / "AC" / "Temp")
                select(lbl, "cache", "Windows package isolated temporary files", "*")
                note(folder / "AC" / "INetCookies", "Windows package authentication cookies")
                note(folder / "AC" / "INetHistory", "Windows package browser history")
                for rel in ("AppData", "LocalCache", "LocalState", "RoamingState"):
                    note(folder / rel, "Mixed package overlay; contains directories from other tools on this computer")
                for loc in ("Local", "LocalLow", "Roaming"):
                    for prod in rdef.get("products", []):
                        plbl = add(f"package-{idx}-{loc}-{prod}", folder / "LocalCache" / loc / prod, tag=tag)
                        select(plbl, "cache", "Packaged Claude desktop caches", *electron_cache)
                if cli_cache := rdef.get("cli_cache"):
                    clbl = add(f"package-cli-cache{idx}", folder / "LocalCache" / "Local" / cli_cache)
                    select(clbl, "cache", "Packaged Claude CLI runtime cache", "Cache/*")
        else:
            if "env_only" in rdef:
                val = profile_env(rdef["env_only"])
                if not val:
                    continue
                path = absolute(val)
            elif "env_parent" in rdef:
                path = catalog_path(rdef["catalog"], {**vars_map, "home": env(rdef["env_parent"], home)})
            elif "env" in rdef:
                path = env(rdef["env"], located(rdef, "default"))
            else:
                path = located(rdef, "path")
            if "if_differs_from" in rdef and path == fmt(rdef["if_differs_from"]):
                continue
            add(rdef["label"], path, tag=tag)

    active_labels = {r.label for r in roots}
    for rule_def in cfg.get("rules", []):
        if not _os_matches(rule_def.get("os")):
            continue
        targets: list[str] = []
        if "root" in rule_def:
            if rule_def["root"] in active_labels:
                targets = [rule_def["root"]]
        elif "root_tag" in rule_def:
            targets = [lbl for lbl, _ in tagged.get(rule_def["root_tag"], [])]
        if not targets:
            continue
        group = rule_def["group"]
        desc = rule_def["description"]
        leaf = rule_def.get("leaf", "")
        exclude = tuple(rule_def.get("exclude", ()))
        patterns = list(rule_def.get("patterns", ()))
        for db in rule_def.get("databases", ()):
            patterns.extend(db + suffix for suffix in TRIO)
        for prefix in rule_def.get("electron_prefix", ()):
            patterns.extend(prefix + pat for pat in electron_cache)
        for lbl in targets:
            select(lbl, group, desc, *patterns, leaf=leaf, exclude=exclude)

    for ndef in cfg.get("notes", []):
        if not _os_matches(ndef.get("os")):
            continue
        desc = ndef["description"]
        if "root_tag" in ndef:
            for _, directory in tagged.get(ndef["root_tag"], []):
                note(directory / ndef["sub"], desc)
        elif "env_rel_to" in ndef:
            base = root_paths[ndef["env_rel_to"]]
            val = profile_env(ndef["env"])
            note((base / val) if val else (base / ndef["default_rel"]), desc)
        elif "env" in ndef:
            note(env(ndef["env"], fmt(ndef["default"])), desc)
        else:
            note(fmt(ndef["path"]), desc)

    for name in cfg.get("installed", ()):
        if os.name == "nt":
            candidates = [Path(vars_map["local"]) / "Programs" / name]
            for var in ("ProgramFiles", "ProgramFiles(x86)"):
                if folder := profile_env(var):
                    candidates.append(Path(folder) / name)
        elif sys.platform == "darwin":
            candidates = [Path("/Applications") / f"{name}.app", home / "Applications" / f"{name}.app"]
        else:
            candidates = [Path("/opt") / name, Path("/usr/share") / name,
                          Path(vars_map["data"]) / "applications" / f"{name}.desktop"]
        for path in candidates:
            if os.path.lexists(path):
                installs.append(str(path))

    return roots, rules, mapped, installs


def pattern_matches(name: str, pattern: str) -> bool:
    return fnmatch(name.casefold(), pattern.casefold()) if os.name == "nt" else fnmatch(name, pattern)


def matching(root: Path, rule: Rule):
    folders = [root]
    device = root.stat().st_dev
    parts = rule.pattern.split("/")
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        next_folders = []
        for folder in folders:
            for child in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
                if protected(child.name) or not pattern_matches(child.name, part):
                    continue
                if last:
                    if rule.exclude and any(pattern_matches(child.name, ex) for ex in rule.exclude):
                        continue
                    if not rule.leaf or re.fullmatch(rule.leaf, child.name, re.IGNORECASE):
                        yield child
                else:
                    info = child.lstat()
                    if (stat.S_ISDIR(info.st_mode) and not link(info) and info.st_dev == device
                            and not os.path.ismount(child) and not os.path.lexists(child / ".git")):
                        next_folders.append(child)
        folders = next_folders


def matches_path(root: Path, path: Path, rules: list[Rule]) -> bool:
    if not path.is_relative_to(root) or path == root:
        return False
    parts = path.relative_to(root).parts
    if any(protected(part) for part in parts):
        return False
    for rule in rules:
        pattern = rule.pattern.split("/")
        if len(parts) != len(pattern):
            continue
        if not all(pattern_matches(name, glob) for name, glob in zip(parts, pattern)):
            continue
        if rule.exclude and any(pattern_matches(parts[-1], ex) for ex in rule.exclude):
            continue
        if rule.leaf and not re.fullmatch(rule.leaf, parts[-1], re.IGNORECASE):
            continue
        return True
    return False


def inspect(path: Path, device: int, *, root: Path | None = None, mounts: set[str] = frozenset()) -> tuple[str, int, int, int, int]:
    """Take a deterministic metadata snapshot without opening file contents."""
    pending = [(path, "")]
    digest = hashlib.sha256()
    size = newest = files = folders = 0
    prot_roots = _protected_roots()
    while pending:
        current, relative = pending.pop()
        if relative and protected(current.name):
            raise Retained(f"contains protected data: {path}")
        if root is not None and _path_in_keep(current, root):
            raise Retained(f"contains keep-listed data: {path}")
        if any(retention.within(current, p) for p in prot_roots):
            raise Retained(f"contains protected Fieldkit path: {path}")
        info = current.lstat()
        if link(info) or info.st_dev != device or str(current) in mounts or os.path.ismount(current):
            raise Retained(f"contains a link or crosses a volume: {path}")
        if not owner_allowed(current, info):
            raise Retained(f"contains entries owned by another user: {path}")
        if stat.S_ISDIR(info.st_mode):
            folders += 1
            children = sorted(current.iterdir(), key=lambda p: p.name)
            names = {child.name.casefold() for child in children}
            if names & {".git", ".hg", ".svn"}:
                raise Retained(f"contains a Git or VCS checkout: {path}")
            if {"head", "objects", "refs"} <= names:
                raise Retained(f"contains a bare Git repository: {path}")
            pending.extend((child, relative + "/" + child.name) for child in reversed(children))
        elif stat.S_ISREG(info.st_mode):
            if info.st_nlink != 1:
                raise Retained(f"contains a hard-linked file: {path}")
            files += 1
            size += info.st_size
        else:
            raise Retained(f"contains a special file: {path}")
        newest = max(newest, info.st_mtime_ns)
        digest.update(repr((relative, info.st_dev, info.st_ino, info.st_mode,
                            info.st_nlink, info.st_size, info.st_mtime_ns)).encode("utf-8", "surrogatepass"))
    return digest.hexdigest(), size, newest, files, folders


def inventory(roots: list[Root], rules: list[Rule], groups: set[str], cutoff: int | None):
    candidates, retained, errors = {}, [], []
    mounts = retention.mount_paths()
    for root in roots:
        if not os.path.lexists(root.path):
            continue
        try:
            root_info = validate_root(root.path)
        except Retained as exc:
            retained.append(str(exc))
            continue
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            continue
        for rule in rules:
            if rule.root != root.label or rule.group not in groups:
                continue
            try:
                for path in matching(root.path, rule):
                    candidates.setdefault(path, (root.path, rule, root_info.st_dev))
            except OSError as exc:
                errors.append(str(exc))
    items = []
    selected = set()
    for path, (root, rule, device) in sorted(candidates.items(), key=lambda pair: len(pair[0].parts)):
        if any(parent in selected for parent in path.parents):
            continue
        try:
            fingerprint, size, newest, files, folders = inspect(path, device, root=root, mounts=mounts)
            if cutoff is not None and newest >= cutoff:
                raise Retained(f"newer than the age cutoff: {path}")
            items.append(Item(root, path, rule.group, rule.description, fingerprint, size, newest, files, folders))
            selected.add(path)
        except Retained as exc:
            retained.append(str(exc))
        except OSError as exc:
            errors.append(str(exc))
    # Never take a SQLite database while leaving an existing journal or sidecar behind.
    planned = {item.path for item in items}
    incomplete = set()
    for item in items:
        path = item.path
        suffix = next((x for x in SQLITE_COMPANIONS if path.name.endswith(x)), "")
        base = path.with_name(path.name.removesuffix(suffix)) if suffix else path
        if base.suffix.casefold() not in {".db", ".sqlite", ".sqlite3", ".vscdb"}:
            continue
        family = {base, *(base.with_name(base.name + suffix) for suffix in SQLITE_COMPANIONS)}
        if any(os.path.lexists(member) and member not in planned for member in family):
            retained.append(f"SQLite database or sidecar was excluded from the same plan: {base}")
            incomplete.update(family)
    return [item for item in items if item.path not in incomplete], sorted(set(retained)), errors


def processes(pattern: str) -> list[int]:
    """Return matching process IDs. Uses psutil when available, falling back to OS tools."""
    rx = re.compile(pattern, re.IGNORECASE)
    runtime = re.compile(r"^(?:node|bun|deno|electron|code)(?:\.exe)?$", re.I)
    rows: list[tuple[int, str, list[str]]] = []
    try:
        import psutil
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                pid = proc.info.get("pid")
                name = proc.info.get("name") or ""
                cmdline = proc.info.get("cmdline") or []
                if pid is not None:
                    rows.append((int(pid), name, list(cmdline)))
            except (psutil.Error, OSError):
                continue
    except ImportError:
        if os.name == "nt":
            powershell = shutil.which("powershell.exe") or shutil.which("pwsh")
            if not powershell:
                raise OSError("PowerShell or psutil is required to verify that the application is closed")
            script = (
                "$ErrorActionPreference='Stop';"
                "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new();"
                "@(Get-CimInstance Win32_Process | Select-Object ProcessId,Name,CommandLine)"
                "|ConvertTo-Json -Compress"
            )
            result = fkproc.run([powershell, "-NoProfile", "-NonInteractive", "-Command", script],
                                capture_output=True, timeout=20, check=True, text=True, encoding="utf-8")
            records = json.loads(result.stdout)
            if isinstance(records, dict):
                records = [records]
            for row in records or []:
                argv = re.findall(r'"[^"]*"|\'[^\']*\'|\S+', row["CommandLine"] or "")
                rows.append((int(row["ProcessId"]), row["Name"] or "", argv))
        else:
            result = fkproc.run(["ps", "-axww", "-o", "pid=", "-o", "comm=", "-o", "args="],
                                capture_output=True, timeout=20, check=True, text=True, errors="replace")
            for line in result.stdout.splitlines():
                parts = line.strip().split(None, 2)
                if len(parts) == 3:
                    rows.append((int(parts[0]), parts[1], re.findall(r'"[^"]*"|\'[^\']*\'|\S+', parts[2])))
    found = []
    self_pid = os.getpid()
    for pid, name, argv in rows:
        if pid == self_pid:
            continue
        base = re.split(r"[\\/]", name)[-1]
        entry = re.split(r"[\\/]", argv[0].strip("\"'"))[-1] if argv else ""
        if rx.fullmatch(base) or rx.fullmatch(entry) or (runtime.fullmatch(base) and any(
            rx.fullmatch(component)
            for token in argv[1:5]
            for component in re.split(r"[\\/]", token.strip("\"'"))
        )):
            found.append(pid)
    return found


def require_closed(pattern: str):
    pids = processes(pattern)
    if pids:
        raise ValueError("Close the application and its helpers before continuing. Matching PIDs: "
                         + ", ".join(map(str, pids)))


def rename_exclusive(source: Path, destination: Path):
    """Atomic, same-volume move that cannot replace an existing destination."""
    if os.name == "nt":
        os.rename(source, destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    source_b, destination_b = os.fsencode(source), os.fsencode(destination)
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        result = libc.renameat2(-100, source_b, -100, destination_b, 1)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        result = libc.renamex_np(source_b, destination_b, 4)
    else:
        raise OSError(errno.ENOTSUP, "this system lacks an atomic no-overwrite move")
    if result != 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number), str(source), None, str(destination))


def private_directory(path: Path, mode=0o700, exist_ok=False):
    folder_chain(path.parent)
    try:
        path.mkdir(mode=mode)
    except FileExistsError:
        if not exist_ok:
            raise
    else:
        if ELEVATED_PROFILE and os.name != "nt":
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                own_new_fd(fd)
            finally:
                os.close(fd)
    folder_chain(path)


def open_private(path: Path, *, existing=False):
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600 if os.name != "nt" else 0o666)
    except FileExistsError:
        if not existing:
            raise
        fd = os.open(path, flags)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not owner_allowed(path, info):
            os.close(fd)
            raise Retained(f"unsafe operation lock: {path}")
    else:
        try:
            own_new_fd(fd)
        except OSError:
            os.close(fd)
            raise
    return fd


@contextmanager
def lock(root: Path, profile: str):
    state = root / f"{PREFIX}locks"
    private_directory(state, exist_ok=True)
    path = state / f"{profile}.lock"
    if os.path.lexists(path):
        info = path.lstat()
        if link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise Retained(f"unsafe operation lock: {path}")
    with os.fdopen(open_private(path, existing=True), "r+b") as stream:
        if os.name == "nt":
            import msvcrt
            if not os.fstat(stream.fileno()).st_size:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def append(stream, value):
    stream.write(json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


def make_batches(profile: str, items: list[Item]):
    by_root: dict[Path, list[Item]] = {}
    for item in items:
        by_root.setdefault(item.root, []).append(item)
    return [(root / (PREFIX + profile + "-" + uuid4().hex), batch)
            for root, batch in by_root.items()]


def quarantine(profile: str, batches, pattern: str):
    require_closed(pattern)
    mounts = retention.mount_paths()
    receipts = []
    for folder, batch in batches:
        root = folder.parent
        validate_root(root)
        with lock(root, profile):
            require_closed(pattern)
            private_directory(folder)
            manifest = folder / "manifest.jsonl"
            with os.fdopen(open_private(manifest), "w", encoding="utf-8") as stream:
                append(stream, {"schema": 1, "profile": profile, "root": str(root)})
                device = root.stat().st_dev
                last_probe = time.monotonic()
                for number, item in enumerate(batch, 1):
                    if time.monotonic() - last_probe > 3:
                        require_closed(pattern)
                        last_probe = time.monotonic()
                    folder_chain(item.path.parent)
                    if inspect(item.path, device, root=root, mounts=mounts)[0] != item.fingerprint:
                        raise ValueError(f"item changed after preview: {item.path}")
                    slot = f"{number:06}"
                    destination = folder / slot
                    relative = item.path.relative_to(root).as_posix()
                    append(stream, {"slot": slot, "source": relative, "fingerprint": item.fingerprint})
                    rename_exclusive(item.path, destination)
                    append(stream, {"moved": slot})
                append(stream, {"complete": True})
            receipts.append(str(manifest))
    return receipts


def human_size(size: int) -> str:
    if size < 1024:
        return f"{size:,} bytes"
    for exponent, unit in enumerate(("KiB", "MiB", "GiB", "TiB"), 1):
        amount = size / 1024**exponent
        if amount < 1024 or unit == "TiB":
            return f"{amount:,.2f} {unit} ({size:,} bytes)"
    return f"{size:,} bytes"


def console_input_available():
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    if os.name != "nt":
        return True
    import msvcrt

    mode = ctypes.c_uint()
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))


def wait_to_close_console():
    try:
        if console_input_available():
            print("\nPress Enter to close this administrator window.", file=sys.stderr, flush=True)
            asking.read(ask=lambda _: sys.stdin.readline())
    except (KeyboardInterrupt, OSError, ValueError):
        pass


RESTORE_LINES_MOST = 20000   # a list behind `list` is bounded too; the rest is counted, never walked


def restore_lines(present):
    """Every object of a restore and every file inside a folder object, one line each (shown behind `list`)."""
    out = []
    for source, target, amount in present:
        out.append(f"  {target}  ({human_size(amount)})")
        if source.is_dir() and not source.is_symlink():
            for here, _, names in os.walk(source):
                for name in sorted(names):
                    if len(out) >= RESTORE_LINES_MOST:
                        return out + [f"  ... more files inside {target}: not listed"]
                    out.append(f"    {target / Path(here).relative_to(source) / name}")
    return out


def confirm(args, action: str, screen=(), full=()) -> bool:
    if args.yes:
        return True
    if not console_input_available():
        raise ValueError("No interactive terminal. Review the plan and use --yes only if you intend to proceed.")
    def typed(prompt):
        print(prompt, end="", file=sys.stderr, flush=True)
        return sys.stdin.readline()
    return asking.yes(f"{action} [y/n] ", screen, full, words=("y", "yes"), ask=typed,
                      say=lambda text: print(text, file=sys.stderr, flush=True))


def shown_or_above(args, value, path, stream):
    """The summary of a move: printed, or, when a person is about to be asked, the lines above that question."""
    if args.yes or not console_input_available():
        compact(args, value, path, stream)
        return ()
    import io
    out = io.StringIO()
    compact(args, value, path, out)
    return out.getvalue().strip().split("\n")


def print_plan(value, stream=None):
    stream = sys.stdout if stream is None else stream
    print(f'{value["product"]} — {value["mode"]}', file=stream)
    descriptions = {"cache": "cache or logs", "history": "history or session data",
                    "scratch": "generated files or scratch", "state": "optional application state"}
    for item in value["items"]:
        print(f'  {item["path"]}', file=stream)
        print(f'    {descriptions[item["group"]]} · {human_size(item["bytes"])} · {item["description"]}', file=stream)
        print(f'    To: {item["destination"]}', file=stream)
    for label in ("retained", "errors"):
        for message in value[label]:
            print(f"  {label}: {message}", file=stream)
    total = human_size(value["bytes"])
    print(f'\nTotal selected: {len(value["items"]):,} objects · {total}', file=stream)
    if value["destinations"]:
        print("\nQuarantine destinations on this computer:", file=stream)
        for destination in value["destinations"]:
            print(f'  FROM {destination["root"]}', file=stream)
            print(f'    TO {destination["folder"]}', file=stream)
            print(f'    {destination["count"]:,} objects · {human_size(destination["bytes"])}', file=stream)
            print(f'    Restore using {destination["manifest"]}', file=stream)
        print("Quarantine uses space on the same drive. The manifest records the destination of each item.", file=stream)
    if value["mode"] == "preview":
        print("Preview only. No files were moved. A later --apply prints its own exact destinations.", file=stream)
    elif value["errors"]:
        print("Apply blocked by scan errors. No files were moved.", file=stream)
    elif not value["items"]:
        print("Nothing matched the selected cleanup rules.", file=stream)
    stream.flush()


def manifest_data(path: Path, profile: str, roots: list[Root], rules: list[Rule]):
    folder = path.parent
    folder_chain(folder)
    info = path.lstat()
    if path.name != "manifest.jsonl" or link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("expected a regular quarantine manifest")
    folder_rx = re.escape(PREFIX + profile + "-") + r"[0-9a-f]{32}"
    if not re.fullmatch(folder_rx, folder.name):
        raise ValueError("expected a quarantine directory for this product")
    with path.open(encoding="utf-8") as stream:
        head = json.loads(stream.readline(4096))
        root = folder.parent
        if head != {"schema": 1, "profile": profile, "root": str(root)}:
            raise ValueError("manifest header does not match the product and location")
        matched_labels = {item.label for item in roots if root == item.path}
        validate_root(root)
        root_rules = [rule for rule in rules if rule.root in matched_labels]
        if not root_rules:
            raise ValueError("manifest root is not in the current discovery map; pass its original --root override")
        entries = {}
        for line in stream:
            if not line.endswith("\n"):
                break
            row = json.loads(line)
            if "slot" not in row:
                continue
            slot = row["slot"]
            relative = Path(row["source"])
            original = root / relative
            if (not re.fullmatch(r"[0-9]{6,}", slot) or slot in entries
                    or not re.fullmatch(r"[0-9a-f]{64}", row["fingerprint"])
                    or relative.is_absolute() or relative.drive or ".." in relative.parts
                    or not matches_path(root, original, root_rules)):
                raise ValueError("unsafe or duplicated recovery entry")
            entries[slot] = (original, row["fingerprint"])
    if {p.name for p in folder.iterdir()} - {"manifest.jsonl", *entries}:
        raise ValueError("quarantine contains unrecognized entries")
    return root, entries


def _recycle_folder(folder: Path, recycle_fn=None) -> dict:
    """Send a staging folder to the OS Trash using cleanslate.recycle (or sudo handoff on elevated POSIX)."""
    if recycle_fn is not None:
        res = recycle_fn(folder)
        return res if isinstance(res, dict) else {"ok": bool(res), "output": "", "error": ""}
    if ELEVATED_PROFILE and os.name != "nt":
        sudo = shutil.which("sudo")
        if not sudo:
            raise OSError("sudo is required to send files to the initiating user's Trash")
        command = [sys.executable, "-m", "fieldkit", "size", "recycle", str(folder), "--whole-folder", "--json",
                   "--plan-files", "100000000", "--plan-bytes", "100T"]
        settings = ELEVATED_PROFILE["env"]
        if "XDG_DATA_HOME" in settings:
            command[:0] = ["/usr/bin/env", "XDG_DATA_HOME=" + settings["XDG_DATA_HOME"]]
        command[:0] = [sudo, "-H", "-u", f"#{ELEVATED_PROFILE['uid']}", "--"]
        outcome = fkproc.run(command, capture_output=True, text=True, errors="replace", timeout=1800)
        return {"ok": outcome.returncode == 0 and not os.path.lexists(folder),
                "exit": outcome.returncode, "output": outcome.stdout.strip(), "error": outcome.stderr.strip()}
    return cleanslate.recycle(folder)


def recover(args, profile: str, roots: list[Root], rules: list[Rule], pattern: str, *, recycle_fn=None):
    manifest = absolute(args.restore or args.recycle)
    root, _ = manifest_data(manifest, profile, roots, rules)
    require_closed(pattern)
    mounts = retention.mount_paths()
    with lock(root, profile):
        require_closed(pattern)
        root, entries = manifest_data(manifest, profile, roots, rules)
        device = root.stat().st_dev
        present = []
        for slot, (target, fingerprint) in entries.items():
            source = manifest.parent / slot
            if os.path.lexists(source):
                signature, size, *_ = inspect(source, device, mounts=mounts)
                if signature != fingerprint:
                    raise ValueError(f"quarantined item changed: {source}")
                if args.restore:
                    folder_chain(target.parent)
                    if os.path.lexists(target):
                        raise FileExistsError(f"restore destination already exists: {target}")
                present.append((source, target, size))
        size = sum(size for _, _, size in present)
        if args.restore:
            if present:
                head = f"Restore {len(present)} objects ({human_size(size)}) from {manifest.parent}"
                full = [head] + restore_lines(present) if args.details else ()
                if not confirm(args, "Restore these files?", [head], full):
                    return {"mode": "canceled", "restored": 0, "manifest": str(manifest)}
            for source, target, _ in reversed(present):
                folder_chain(target.parent)
                rename_exclusive(source, target)
            return {"restored": len(present), "bytes": size, "manifest": str(manifest),
                    "restored_items": [{"source": str(source), "path": str(target), "bytes": size}
                                       for source, target, size in present]}
        print(f"Send to the platform trash: {manifest.parent}", file=sys.stderr)
        print(f"  {len(present)} data objects · {human_size(size)} plus the recovery manifest", file=sys.stderr)
        if not confirm(args, "Move this quarantine to the trash?"):
            return {"mode": "canceled", "manifest": str(manifest)}
        receipt = _recycle_folder(manifest.parent, recycle_fn=recycle_fn)
        if not receipt.get("ok") or os.path.lexists(manifest.parent):
            raise OSError(f"Fieldkit did not recycle {manifest.parent}: {receipt.get('error') or receipt.get('exit')}")
        return {"recycled": str(manifest.parent), "count": len(present), "bytes": size,
                "manifest": str(manifest), "receipt": receipt.get("output", "")}


def report(args, value):
    if args.json:
        print(json.dumps(value, indent=2, ensure_ascii=True))
        return
    if "rules" in value:
        print(f'{value["product"]} — cleanup path map')
        print("\nInstallations found:")
        for program in value["installations"]:
            print(f"  {program}")
        print("\nResolved roots:")
        for root in value["roots"]:
            state = "present" if root["present"] else "missing"
            print(f'  [{state}] {root["label"]}: {root["path"]}')
        print("\nPaths eligible by rule (wildcards are resolved in the normal preview):")
        for rule in value["rules"]:
            group = "optional state" if rule["group"] == "state" else rule["group"]
            print(f'  [{group}] {rule["path"]}')
            print(f'    {rule["description"]}')
            if rule["leaf"]:
                print(f'    Filename must also match: {rule["leaf"]}')
        print("\nPaths that are mapped and preserved:")
        for mapped in value["mapped_only"]:
            print(f'  {mapped["path"]}')
            print(f'    {mapped["description"]}')
        return
    if "items" in value:
        print_plan(value)
    elif value.get("mode") == "canceled":
        print("Canceled. No files were moved.")
    elif "restored" in value:
        print(f'Restored {value["restored"]} objects ({human_size(value["bytes"])}).')
        print(f'Recovery manifest: {value["manifest"]}')
    elif "recycled" in value:
        print(value["receipt"])


def age_cutoff(value, now=None):
    return retention.age_cutoff(value, now=now, default_unit="d")


def terminal_args(raw):
    """Normalize explicit aliases and a trailing age. Never execute a guessed typo."""
    argv = list(raw)
    action = None
    for width in (2, 1):
        alias = tuple(word.casefold() for word in argv[:width])
        if len(alias) == width and alias in COMMANDS:
            action = COMMANDS[alias]
            argv = argv[width:]
            break
    if action is None and argv and argv[0] in AGE_ACTIONS:
        action = argv.pop(0)
    if argv and argv[0].casefold() in {"all", "any-age"} and action in AGE_ACTIONS:
        argv.pop(0)
    if argv and re.fullmatch(r"\d+\s*[a-zA-Z]*", argv[0]) and (action is None or action in AGE_ACTIONS):
        age = argv.pop(0)
        if age.isdigit() and argv and argv[0].casefold() in (set(DURATION_UNITS) | MONTHS | YEARS):
            age += argv.pop(0)
        age_cutoff(age)
        argv[:0] = ["--older-than", age]
    if action:
        argv.insert(0, action)
    if {"--preview", "--dry-run", "-n"}.intersection(argv):
        argv = [word for word in argv if word not in {"--clean-slate", "--clean-now", "--trash-now", "--apply", "-a"}]
    return argv


def report_location(args, profile: str) -> Path:
    if args.report:
        path = absolute(args.report)
        folder_chain(path.parent)
    else:
        home = absolute(profile_home())
        if os.name == "nt":
            data = env("LOCALAPPDATA", home / "AppData" / "Local")
            folder = data / "AI-Profile-Cleaners" / "Reports"
            mode = 0o777
        else:
            folder = home / ".ai-profile-cleaners" / "reports"
            mode = 0o700
        for ancestor in (folder.parent, folder):
            private_directory(ancestor, mode=mode, exist_ok=True)
        now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        extension = ".json" if args.compact_report else ".md"
        path = folder / f"{profile}-{now}-{uuid4().hex[:12]}{extension}"
    if path.suffix.casefold() not in {".md", ".json"}:
        raise ValueError("--report needs a .md or .json file")
    return path


def open_report(args, profile: str):
    path = report_location(args, profile)
    return path, os.fdopen(open_private(path), "w+", encoding="utf-8")


def summarize_paths(items: list[Item]):
    roots, folders = {}, {}
    for item in items:
        roots.setdefault(item.root, [0, 0, 0, 0])
        parts = item.path.relative_to(item.root).parts
        folder = item.root / parts[0] if len(parts) > 1 or item.folders else item.root
        for counts in (roots[item.root], folders.setdefault(folder, [0, 0, 0, 0])):
            counts[0] += item.files
            counts[1] += item.folders
            counts[2] += item.size
            counts[3] += 1

    def rows(entries):
        return [{"path": str(path), "files": files, "folders": folders_n, "bytes": size, "targets": targets}
                for path, (files, folders_n, size, targets) in sorted(
                    entries.items(), key=lambda entry: (-entry[1][2], str(entry[0]).casefold()))]

    breakdown = {path: counts for path, counts in folders.items() if roots.get(path) != counts}
    return rows(roots), rows(breakdown)


def summary_data(value, path, limit=REPORT_ROWS):
    data = {key: value[key] for key in (
        "product", "mode", "elevated", "selected", "files", "folders", "bytes", "older_than",
        "cutoff_utc", "destination", "moved", "trashed", "trashed_bytes", "manifest", "error",
        "inventory", "restored", "recycled", "count",
    ) if key in value}
    data["report"] = str(path)
    if "selected" in value:
        data.update(
            retained=len(value["retained"]), errors=len(value["errors"]),
            issue_examples=[line[:300] for line in value["errors"][:3]],
            pending=[entry["manifest"] for entry in value.get("pending", [])][:limit],
        )
        if value["mode"] in {"planned", "quarantined", "partial", "failed"}:
            data["staging"] = [entry["folder"] for entry in value["destinations"][:limit]]
        for key in ("by_root", "by_folder"):
            data[key] = value[key][:limit]
            data[key + "_omitted"] = max(0, len(value[key]) - limit)
    elif "roots" in value:
        data.update(
            roots=value["roots"][:limit], root_count=len(value["roots"]),
            rule_count=len(value["rules"]),
        )
    return data


def path_lines(rows, limit):
    for row in rows[:limit]:
        yield (f'  {row["path"]}\n'
               f'    {row["files"]:,} files · {row["folders"]:,} folders · {human_size(row["bytes"])}')


def markdown_summary(data):
    title = data.get("product", "AI profile cleaner")
    lines = [f'# {title} — {data["mode"]}']
    if data.get("elevated"):
        lines.extend(("", "Ran with administrator privileges."))
    if "selected" in data:
        lines.extend(("", f'**Selected {data["selected"]:,} cleanup targets** containing '
                      f'{data["files"]:,} files and {data["folders"]:,} folders, '
                      f'{human_size(data["bytes"])}.',
                      f'Retained checks: {data["retained"]:,}. Scan or action errors: {data["errors"]:,}.'))
        age = data.get("older_than")
        lines.append(f'Age filter: older than {age} (before {data["cutoff_utc"]}).' if age else "Age filter: any age.")
        if data["mode"] == "preview":
            lines.append("Preview only. No files were moved.")
        if "trashed" in data:
            lines.append(f'Sent to Trash: {data["trashed"]:,} targets, {human_size(data["trashed_bytes"])}.')
        elif data.get("moved"):
            lines.append(f'Moved to local quarantine: {data["moved"]:,} targets.')
        elif data.get("destination"):
            lines.append(f'Cleanup destination: {data["destination"]}.')
        for key, label in (("by_root", "Profile locations"), ("by_folder", "Folders within those locations")):
            if not data[key]:
                continue
            lines += ["", f"## {label}", "", "| Absolute path | Files | Folders | Size |",
                      "| --- | ---: | ---: | ---: |"]
            for row in data[key]:
                safe = row["path"].replace("|", r"\|").replace("\n", r"\n").replace("\r", r"\r")
                safe = "`" + safe + "`" if "`" not in safe else safe.replace("`", "&#96;")
                lines.append(f'| {safe} | {row["files"]:,} | {row["folders"]:,} | {human_size(row["bytes"])} |')
            if data[key + "_omitted"]:
                lines.extend(("", f'{data[key + "_omitted"]:,} additional paths. Use --inventory for the detailed list.'))
        lines.extend(("", "Counts cover selected contents, including files inside selected folders. "
                      "Folder rows break down the profile totals and should not be added to them."))
        if data["issue_examples"]:
            lines.extend(("", "## Error examples", *("- " + issue for issue in data["issue_examples"])))
        if data.get("staging"):
            lines.extend(("", "## Staging locations", *("- " + path for path in data["staging"])))
        if data["pending"]:
            lines.extend(("", "## Recovery manifests", *("- " + item for item in data["pending"])))
    elif "roots" in data:
        lines += ["", f'{data["root_count"]} profile locations with {data["rule_count"]} path rules.', ""]
        lines.extend(f'- {root["path"]} ({"present" if root["present"] else "absent"})' for root in data["roots"])
    else:
        if "restored" in data:
            lines.extend(("", f'Restored: {data["restored"]:,} targets, {human_size(data["bytes"])}.'))
        if "recycled" in data:
            lines.extend(("", f'Sent to Trash: {data["count"]:,} targets, {human_size(data["bytes"])}.'))
        for key in ("manifest", "error"):
            if key in data:
                lines.extend(("", f'{key.title()}: {data[key]}'))
    if data.get("inventory"):
        lines.extend(("", f'Full JSON inventory: {data["inventory"]}'))
    return "\n".join(lines) + "\n"


def write_report(stream, data, args, path: Path):
    stream.seek(0)
    data["elevated"] = is_elevated()
    if args.inventory and (path.suffix.casefold() == ".md" or args.compact_report):
        detail_path = path.with_suffix(".inventory.json")
        existing = "inventory" in data
        if not existing:
            data["inventory"] = str(detail_path)
        with os.fdopen(open_private(detail_path, existing=existing), "w", encoding="utf-8") as detail:
            detail.seek(0)
            json.dump({"schema": 2, **data}, detail, ensure_ascii=True, separators=(",", ":"))
            detail.truncate()
            detail.flush()
            os.fsync(detail.fileno())
    if path.suffix.casefold() == ".md":
        stream.write(markdown_summary(summary_data(data, path)))
        if args.json:
            relay = json.dumps(summary_data(data, path, TERMINAL_ROWS), ensure_ascii=True, separators=(",", ":"))
            stream.write("\n<!-- summary " + relay.replace("-", chr(92) + "u002d") + " -->\n")
    else:
        payload = summary_data(data, path) if args.compact_report else data
        json.dump({"schema": 2, **payload}, stream, ensure_ascii=True, separators=(",", ":"))
        stream.write("\n")
    stream.truncate()
    stream.flush()
    os.fsync(stream.fileno())


def compact(args, value, path: Path, stream=None, *, show_details=True):
    stream = sys.stdout if stream is None else stream
    summary = {"product": value.get("product"), "mode": value.get("mode", "targets"),
               "report": str(path), "elevated": value.get("elevated", False)}
    selected = value.get("selected", 0)
    if "selected" in value:
        summary.update(selected=selected, bytes=value["bytes"], moved=value.get("moved", 0),
                       retained=len(value["retained"]), errors=len(value["errors"]),
                       older_than=value.get("older_than"), destination=value.get("destination"))
        if "trashed" in value:
            summary.update(trashed=value["trashed"], trashed_bytes=value["trashed_bytes"],
                           pending=len(value["pending"]))
    else:
        summary.update(roots=len(value["roots"]), rules=len(value["rules"]))
    if args.json and stream is sys.stdout:
        print(json.dumps(summary_data(value, path, TERMINAL_ROWS), separators=(",", ":")), file=stream, flush=True)
        return
    if show_details and args.details:
        if "items" in value:
            print_plan(value, stream)
        else:
            report(args, value)
    privilege = " (administrator)" if summary["elevated"] else ""
    print(f'{summary["product"]} — {summary["mode"]}{privilege}', file=stream)
    if "selected" in value:
        print(f'  Selected: {selected:,} targets containing {value["files"]:,} files and '
              f'{value["folders"]:,} folders ({human_size(value["bytes"])}).', file=stream)
        for key, label in (("by_root", "Profile locations"), ("by_folder", "Largest folders within those locations")):
            if value[key]:
                print(f"  {label} (selected data)", file=stream)
                for line in path_lines(value[key], TERMINAL_ROWS):
                    print(line, file=stream)
                if len(value[key]) > TERMINAL_ROWS:
                    print(f"  {len(value[key]) - TERMINAL_ROWS:,} additional paths. See the summary report.", file=stream)
        if value.get("older_than"):
            print(f'  Age: older than {value["older_than"]} (before {value["cutoff_utc"]}).', file=stream)
        if "trashed" in value:
            print(f'  Sent to Trash: {value["trashed"]:,} objects ({human_size(value["trashed_bytes"])}).', file=stream)
            if value["pending"]:
                print(f'  Quarantines still on disk: {len(value["pending"])}. See the report for recovery paths.', file=stream)
        elif value.get("pending"):
            print(f'  Staging was interrupted. {len(value["pending"])} recovery manifests are in the report.', file=stream)
        elif summary["moved"]:
            print(f'  Moved: {summary["moved"]:,} objects to local quarantine.', file=stream)
        else:
            label = "Destination if you run clean slate" if value["mode"] == "preview" else "Destination"
            print(f'  {label}: {summary["destination"]}.', file=stream)
        if summary["errors"]:
            print(f'  Errors: {summary["errors"]}. Details are in the report.', file=stream)
        if summary["retained"]:
            print(f'  Retained: {summary["retained"]:,} objects or boundaries.', file=stream)
        if value["mode"] == "preview":
            print("  Preview only. No files were moved.", file=stream)
    else:
        print(f'  {summary["roots"]} roots, {summary["rules"]} absolute path rules.', file=stream)
    if value.get("inventory"):
        print(f'  Full JSON inventory: {value["inventory"]}', file=stream)
    label = "Full JSON report" if path.suffix.casefold() == ".json" and not args.compact_report else "Summary report"
    print(f"  {label}: {path}", file=stream, flush=True)


def send_staging_to_trash(receipts, destinations, *, recycle_fn=None):
    trashed, moved_bytes, pending = 0, 0, []
    for manifest, item in zip(receipts, destinations):
        folder = Path(manifest).parent
        try:
            outcome = _recycle_folder(folder, recycle_fn=recycle_fn)
            item["trash_receipt"] = outcome.get("output", "")
            item["trashed"] = False
            if not outcome.get("ok") or os.path.lexists(folder):
                raise OSError(f"Fieldkit recycle failed: {outcome.get('error') or outcome.get('exit')}")
            item["trashed"] = True
            trashed += item["count"]
            moved_bytes += item["bytes"]
        except (OSError, subprocess.SubprocessError) as exc:
            pending.append({"manifest": manifest, "error": str(exc)})
    return {"trashed": trashed, "trashed_bytes": moved_bytes, "pending": pending}


def windows_sid():
    kernel = ctypes.windll.kernel32
    buffer = ctypes.create_unicode_buffer(32768)
    length = kernel.GetSystemDirectoryW(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise OSError("Cannot locate the Windows system directory")
    result = fkproc.run(
        [str(Path(buffer.value) / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
        capture_output=True, text=True, errors="replace", check=True, timeout=10,
    )
    match = re.search(r'"(S-[0-9-]+)"', result.stdout)
    if not match:
        raise OSError("Cannot verify the current Windows account")
    return match.group(1)


def windows_runas(command):
    from fieldkit.core.adminask import may_ask_admin, refusal
    if not may_ask_admin():
        raise OSError(refusal("capture profiles", "fieldkit capture profiles"))
    from ctypes import wintypes

    class ShellExecuteInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
        ]

    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    shell.ShellExecuteExW.argtypes = (ctypes.POINTER(ShellExecuteInfo),)
    shell.ShellExecuteExW.restype = wintypes.BOOL
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    request = ShellExecuteInfo()
    request.cbSize = ctypes.sizeof(request)
    request.fMask = 0x40 | 0x100
    request.lpVerb = "runas"
    request.lpFile = command[0]
    request.lpParameters = subprocess.list2cmdline(command[1:])
    request.lpDirectory = str(Path.cwd())
    request.nShow = 1
    if not shell.ShellExecuteExW(ctypes.byref(request)):
        code = ctypes.get_last_error()
        if code == 1223:
            raise OSError("Windows elevation was canceled")
        raise ctypes.WinError(code)
    if not request.hProcess:
        raise OSError("Windows did not return an elevated process handle")
    try:
        if kernel.WaitForSingleObject(request.hProcess, 0xFFFFFFFF) != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        result = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(request.hProcess, ctypes.byref(result)):
            raise ctypes.WinError(ctypes.get_last_error())
        return result.value
    finally:
        kernel.CloseHandle(request.hProcess)


def is_elevated():
    if os.name == "nt":
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return os.geteuid() == 0


def elevation(args, parsed, profile: str, context):
    global ELEVATED_PROFILE
    if context is not None:
        if not args.elevate:
            raise ValueError("Elevation context requires --elevate")
        if os.name == "nt":
            if not is_elevated() or windows_sid() != context["sid"]:
                raise PermissionError("Approve UAC as the same Windows user who started the cleaner")
        else:
            import pwd
            uid = int(os.environ.get("SUDO_UID", "-1"))
            if os.geteuid() != 0 or uid <= 0 or uid != context["uid"]:
                raise PermissionError("Start the cleaner as your normal user with --elevate")
            account = pwd.getpwuid(uid)
            if Path(context["home"]) != Path(account.pw_dir).resolve() or context["gid"] != account.pw_gid:
                raise PermissionError("The elevated profile does not match the initiating account")
        args.compact_report = context.get("compact_report", args.compact_report)
        ELEVATED_PROFILE = context
        return None

    if os.name == "nt":
        if not args.elevate or is_elevated():
            return None
    elif os.geteuid() == 0:
        raise PermissionError("Start as your normal user and add --elevate to target your personal profile")
    elif not args.elevate:
        return None

    context = {
        "home": str(profile_home().resolve()),
        "temp": str(Path(profile_temp()).resolve()),
        "env": {name: os.environ[name] for name in PROFILE_ENV if name in os.environ},
    }
    command = [sys.executable, "-I", "-B", "-m", "fieldkit", "capture", "clean", profile, *parsed]
    if os.name != "nt":
        import pwd
        sudo = shutil.which("sudo")
        if not sudo:
            raise OSError("Install sudo and start the cleaner from your normal user account")
        account = pwd.getpwuid(os.getuid())
        context.update(uid=account.pw_uid, gid=account.pw_gid, home=str(Path(account.pw_dir).resolve()))
        return fkproc.run([sudo, "--", *command, "--_elevation-context", json.dumps(context)],
                              check=False).returncode

    context["sid"] = windows_sid()
    path = report_location(args, profile)
    if os.path.lexists(path):
        raise FileExistsError(f"report already exists: {path}")
    if not args.report:
        command.extend(("--report", str(path)))
    context["compact_report"] = args.compact_report
    context["wait_to_close"] = (
        not (args.json or args.yes) and sys.stdout is not None and sys.stdout.isatty()
        and console_input_available()
    )
    print("Windows will ask for administrator approval. Review and confirm any cleanup in the new window.",
          file=sys.stderr, flush=True)
    if context["wait_to_close"]:
        print("Press Enter in the administrator window after you finish reading the result.",
              file=sys.stderr, flush=True)
    print(f"  Report: {path}", file=sys.stderr, flush=True)
    status = windows_runas([*command, "--_elevation-context", json.dumps(context)])
    if path.is_file():
        if path.suffix.casefold() == ".md" and args.json:
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    if line.startswith("<!-- summary "):
                        print(line.strip().removeprefix("<!-- summary ").removesuffix(" -->"))
                        break
        elif path.suffix.casefold() == ".md":
            with path.open(encoding="utf-8") as stream:
                print(stream.readline().removeprefix("# ").rstrip())
                shown = 0
                for line in stream:
                    if line.startswith("## Folders within"):
                        break
                    if line.startswith("| "):
                        if shown == TERMINAL_ROWS + 2:
                            continue
                        shown += 1
                    print(line.strip().replace("**", ""))
            print(f"Summary report: {path}")
        else:
            with path.open(encoding="utf-8") as stream:
                value = json.load(stream)
            if args.json:
                payload = {k: v for k, v in value.items() if k != "schema"} if args.compact_report else summary_data(value, path, TERMINAL_ROWS)
                if args.compact_report:
                    for key in ("by_root", "by_folder"):
                        if key in payload:
                            payload[key + "_omitted"] += max(0, len(payload[key]) - TERMINAL_ROWS)
                            payload[key] = payload[key][:TERMINAL_ROWS]
                print(json.dumps(payload, separators=(",", ":")))
            elif "roots" in value or "selected" in value:
                compact(args, value, path, show_details=False)
            else:
                print(f'{value["mode"]}. Report: {path}')
    else:
        print(f"Elevated cleaner exited with code {status}; no report was saved.", file=sys.stderr)
    return status


def restore_windows_console_streams():
    if os.name != "nt":
        return
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetFileType.argtypes = (wintypes.HANDLE,)
    kernel.GetFileType.restype = wintypes.DWORD
    kernel.AttachConsole.argtypes = (wintypes.DWORD,)
    kernel.AttachConsole.restype = wintypes.BOOL

    def handle_type(stream):
        """0 = no stream here (a windowless start); None = a stream of this program's own (a redirect, a test):
        that one is somebody's choice and is never swapped for the console (2026-12-25: a test's typed answer was
        swapped for the real keyboard and CI stood still for 89 minutes, G19.147)."""
        if stream is None:
            return 0
        try:
            number = stream.fileno()
        except (AttributeError, OSError, ValueError):
            return None
        try:
            return kernel.GetFileType(msvcrt.get_osfhandle(number))
        except (OSError, ValueError):
            return 0

    detached = not kernel.GetConsoleCP()
    unavailable = [
        name for name in ("stdout", "stderr", "stdin")
        if (kind := handle_type(getattr(sys, name))) == 0 or (detached and kind == 2)
    ]
    if detached and unavailable:
        kernel.AttachConsole(0xFFFFFFFF)
    for name in unavailable:
        try:
            stream = (open("CONIN$", "r", encoding="utf-8", errors="replace") if name == "stdin"
                      else open("CONOUT$", "w", encoding="utf-8", errors="backslashreplace", buffering=1))
        except OSError:
            continue
        setattr(sys, name, stream)


def list_apps(as_json: bool = False) -> int:
    spec = load_spec().get("profiles", {})
    rows = [{"id": pid, "title": cfg["title"], "aliases": cfg.get("aliases", [])}
            for pid, cfg in sorted(spec.items())]
    if as_json:
        print(json.dumps(rows, indent=1, ensure_ascii=False))
    else:
        for row in rows:
            print(f"  {row['id']:18} {row['title']}  (aliases: {', '.join(row['aliases'])})")
        print("NEXT: fieldkit capture clean APP preview 30s  (or fk APP preview 30s)")
    return 0


def main(profile_name: str, argv=None, *, recycle_fn=None) -> int:
    restore_windows_console_streams()
    profile = resolve_profile(profile_name)
    if not profile:
        print(f"capture clean: unknown app {profile_name!r}. Supported: {', '.join(profile_names())}", file=sys.stderr)
        return 2
    cfg = load_spec()["profiles"][profile]
    title = cfg["title"]
    executable_names = tuple(cfg.get("executables", ()))
    pattern = cfg["process_pattern"]
    aliases_line = ", ".join(cfg.get("aliases", (profile,)))
    examples = (
        "START HERE\n"
        f"  fk {profile} preview 30s      Show what is older than 30 seconds.\n"
        f"  fk {profile} clean slate 30m   Send data older than 30 minutes to Trash.\n"
        f"  fk {profile} clean slate       Send selected data of any age to Trash.\n"
        f"  fk {profile} clean 2 weeks     Same action, using a written age.\n"
        f"  fk {profile} preview 30s --admin   Ask for administrator access and preview.\n"
        f"  fk {profile} targets          Save profile locations. Add --inventory for every rule.\n"
        f"  fk {profile} preview --inventory  Also save every selected path to JSON.\n"
        f"  fk {profile} help             Show examples and aliases.\n"
        "\nDirect Fieldkit command:\n"
        f"  fieldkit capture clean {profile} preview 30s\n"
        f"  fieldkit capture clean {profile} --cache-only\n"
        f"  fieldkit capture clean {profile} --clean-slate 1y\n"
        f"  fieldkit capture clean {profile} --apply\n"
        f"  fieldkit capture clean {profile} --restore MANIFEST\n"
        f"  fieldkit capture clean {profile} --recycle MANIFEST\n"
        "\nCOMMAND ALIASES\n"
        "  Trash now: clean slate, clear slate, clean up, clean-slate, cleanslate,\n"
        "             clean, clear, cleanup, trash, trash now, recycle, recycle now\n"
        "  Preview:   preview, plan, dry-run\n"
        "  Path map:  targets, paths, show targets\n"
        "  Help:      help, ?\n"
        f"  App names: {aliases_line}\n"
        f"  Shortcut:  fk clean-{profile} 30m or fk {profile}-clean 30m\n"
        "  Ages:      30s, 1m, 24h, 7d, 4w, 12mo, 100y; spaces and full unit names work.\n"
    )
    parser = argparse.ArgumentParser(
        prog=f"fieldkit capture clean {profile}",
        description=f"Preview, quarantine, recycle, and restore {title} data.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=examples,
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("-n", "--dry-run", "--preview", action="store_true", help="list actual matches without moving data (default)")
    action.add_argument("--show-targets", "--targets", action="store_true", help="list profile locations; add --inventory for all rules and installation paths")
    action.add_argument("-a", "--apply", action="store_true", help="show the amount and destination, then ask before moving to local quarantine")
    action.add_argument("--clean-slate", "--clean-now", "--trash-now", action="store_true",
                        help="send eligible objects to the platform trash in one command")
    action.add_argument("--restore", "--undo", metavar="MANIFEST", help="restore one quarantine without replacing live files")
    action.add_argument("--recycle", "--trash", "--purge", metavar="MANIFEST",
                        help="send one quarantine to the platform trash through Fieldkit (never deletes permanently)")
    parser.add_argument("--root", action="append", default=[], metavar="LABEL=PATH",
                        help="override a root shown by --show-targets; repeatable")
    parser.add_argument("--cache-only", action="store_true", help="select logs and caches only")
    parser.add_argument("--keep-scratch", action="store_true", help="keep generated work and attachments")
    parser.add_argument("--include-state", "--include-ide-state", action="store_true",
                        help="also select the optional IDE/application state shown by --show-targets")
    parser.add_argument("--skip-appdata", action="store_true", help="skip the desktop and packaged app profiles")
    parser.add_argument("--older-than", "--age", "--keep-last", metavar="AGE",
                        help="keep newer objects, for example 30s, 10m, 24h, 7d, 4w, 12mo, or 100y")
    parser.add_argument("--elevate", "--admin", action="store_true",
                        help="request Windows UAC or sudo for this operation under your personal profile")
    parser.add_argument("--_elevation-context", dest="elevation_context", help=argparse.SUPPRESS)
    parser.add_argument("--report", metavar="FILE", help="save a summary to .md or a full inventory to .json")
    parser.add_argument("--inventory", action="store_true", help="also save a full per-item JSON inventory")
    parser.add_argument("--details", action="store_true", help="also show every path in the terminal")
    parser.add_argument("-y", "--yes", action="store_true", help="skip confirmation for an explicit apply, restore, or recycle")
    parser.add_argument("--json", action="store_true", help="write a compact JSON summary and print its path and key counts as JSON")

    pause_on_exit = False
    try:
        parsed = terminal_args([] if argv is None else argv)
        args = parser.parse_args(parsed)
        args.compact_report = args.json and not (
            args.report and Path(args.report).suffix.casefold() == ".json" and not args.elevation_context
        )
        context = json.loads(args.elevation_context) if args.elevation_context else None
        pause_on_exit = (
            os.name == "nt" and isinstance(context, dict) and context.get("wait_to_close")
            and not (args.json or args.yes)
        )
        result = elevation(args, parsed, profile, context)
        if result is not None:
            return result
        roots, rules, mapped, installations = discover(profile, include_installations=args.show_targets)
        labels = {root.label for root in roots}
        overrides = {}
        for value in args.root:
            label, separator, path = value.partition("=")
            if not separator or label not in labels or not path.strip() or label in overrides:
                raise ValueError("--root expects a unique LABEL=PATH from --show-targets")
            overrides[label] = absolute(path)
        roots = [Root(root.label, overrides.get(root.label, root.path)) for root in roots]
        if args.skip_appdata and not (args.restore or args.recycle):
            roots = [r for r in roots if not r.label.startswith(("desktop", "package"))]
            enabled_roots = {r.label for r in roots}
            rules = [rule for rule in rules if rule.root in enabled_roots]
        if args.show_targets:
            root_paths = {root.label: root.path for root in roots}
            value = {
                "product": title, "mode": "targets",
                "installations": sorted(set(installations + [p for n in executable_names if (p := shutil.which(n))])),
                "roots": [{"label": root.label, "path": str(root.path),
                           "present": os.path.lexists(root.path)} for root in roots],
                "rules": [{**rule.__dict__, "exclude": list(rule.exclude), "path": str(root_paths[rule.root] / rule.pattern)}
                          for rule in rules],
                "mapped_only": mapped,
            }
            path, stream = open_report(args, profile)
            with stream:
                write_report(stream, value, args, path)
            compact(args, value, path)
            return 0
        if args.restore or args.recycle:
            path, stream = open_report(args, profile)
            with stream:
                value = {"product": title, "mode": "recovery planned",
                         "manifest": str(absolute(args.restore or args.recycle))}
                write_report(stream, value, args, path)
                try:
                    result = recover(args, profile, roots, rules, pattern, recycle_fn=recycle_fn)
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    value.update(mode="failed", error=str(exc))
                    write_report(stream, value, args, path)
                    print(f"Recovery failed. Report: {path}", file=sys.stderr)
                    return 3
                value["mode"] = "restored" if args.restore else "recycled"
                value.update(result)
                write_report(stream, value, args, path)
            if args.json:
                brief = {k: v for k, v in value.items() if k not in {"restored_items", "receipt"}}
                brief["report"] = str(path)
                print(json.dumps(brief, separators=(",", ":")))
            else:
                report(args, result)
                if "recycled" in result:
                    print(f'{result["count"]:,} objects ({human_size(result["bytes"])}) sent to Trash.')
                print(f"Report: {path}")
            return 0
        groups = {"cache"} if args.cache_only else {"cache", "history", "scratch"}
        if args.keep_scratch:
            groups.discard("scratch")
        if args.include_state:
            if args.cache_only:
                raise ValueError("--cache-only and --include-state cannot be combined")
            groups.add("state")
        stamp = age_cutoff(args.older_than) if args.older_than else None
        cutoff = int(stamp.timestamp() * 10**9) if stamp else None
        items, retained, errors = inventory(roots, rules, groups, cutoff)
        batches = make_batches(profile, items)
        destinations = [{"root": str(folder.parent), "folder": str(folder),
                         "manifest": str(folder / "manifest.jsonl"), "count": len(batch),
                         "bytes": sum(i.size for i in batch)} for folder, batch in batches]
        by_root, by_folder = summarize_paths(items)
        details = [{"path": str(i.path), "group": i.group, "bytes": i.size, "files": i.files, "folders": i.folders,
                    "description": i.detail,
                    "destination": str(folder / f"{n:06}")}
                   for folder, batch in batches for n, i in enumerate(batch, 1)] if (
                       args.inventory or args.details or (
                           args.report and Path(args.report).suffix.casefold() == ".json" and not args.compact_report
                       )
                   ) else []
        apply = args.apply or args.clean_slate
        destination = ("local quarantine" if args.apply else "the platform Trash or Recycle Bin")
        stage_note = ("Item destinations in this file are staging paths. A successful clean slate moves "
                      "each staging folder to Trash in the same run; see destinations[].trash_receipt. "
                      "If you use --apply instead, the staging folder is kept for local restore.")
        value = {"product": title, "mode": "planned" if apply else "preview",
                 "items": details, "selected": len(items), "destinations": destinations,
                 "files": sum(i.files for i in items), "folders": sum(i.folders for i in items),
                 "by_root": by_root, "by_folder": by_folder, "destination": destination,
                 "destination_note": stage_note,
                 "older_than": args.older_than, "cutoff_utc": stamp.isoformat() if stamp else None,
                 "bytes": sum(i.size for i in items), "retained": retained, "errors": errors}
        path, stream = open_report(args, profile)
        with stream:
            write_report(stream, value, args, path)
            if not apply or errors or not items:
                if errors and apply:
                    value["mode"] = "blocked"
                    write_report(stream, value, args, path)
                compact(args, value, path)
                return 3 if errors else 0
            status_stream = sys.stderr if args.json else sys.stdout
            above = shown_or_above(args, value, path, status_stream)
            try:
                prompt = "Send these objects to the platform trash?" if args.clean_slate else "Move these objects into local quarantine?"
                if not confirm(args, prompt, above):
                    value.update(mode="canceled", moved=0)
                else:
                    receipts = quarantine(profile, batches, pattern)
                    value.update(mode="quarantined", moved=len(items), manifests=receipts)
                    if args.clean_slate:
                        value.update(send_staging_to_trash(receipts, destinations, recycle_fn=recycle_fn))
                        value["mode"] = "partial" if value["pending"] else "recycled"
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                value["mode"] = "failed"
                value["errors"].append(str(exc))
                value["pending"] = [
                    {"manifest": batch["manifest"], "error": "staging did not complete"}
                    for batch in destinations if os.path.lexists(batch["manifest"])
                ]
            write_report(stream, value, args, path)
            compact(args, value, path)
        return 3 if value["mode"] in {"failed", "partial"} else 0
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else (0 if exc.code is None else 2)
    except (OSError, ValueError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        print(f"{title}: {exc}", file=sys.stderr)
        return 3
    finally:
        if pause_on_exit and sys.exc_info()[0] is None:
            wait_to_close_console()
