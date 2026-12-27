#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI.providers.Mapping.Discovery
==============================

Finds every AI coding agent, AI editor, chat app, model family and local model
runner that is installed on this computer, WAS installed and left traces, or
was never here - and writes a map of where each one keeps its program,
sessions, conversations, databases, settings, secrets, logs, caches and models.

ONE CLICK: double-click the START file for your system in this folder
(Windows: "START-Windows.bat", macOS: "START-macOS.command",
Linux: "START-Linux.sh"), or run:   python AI.providers.Mapping.Discovery.py

SAFE: read-only. It lists names, sizes and dates. It never opens, copies,
changes or deletes anything, and it never reads secrets (it only says a
secret file exists). Nothing is sent anywhere: no network at all.

WHY: AI models forget everything when a session ends, so every new session
burns tokens hunting for the same folders. The map it writes
(AI_PATHS_FOR_MODELS.md, ai_providers_map.json) lets a model read the answer
in one go instead.

Works on Windows, Linux and macOS with plain Python 3.8+ (no extra packages).

Options (all optional):
  --out DIR        where to write the map (default: map-<os> in the Fieldkit state folder)
  --quick          skip sizes and the project-folder search (faster)
  --no-open        do not open the result folder at the end
  --only ID,ID     scan only these providers (ids from --list)
  --list           print every provider id the catalog knows and exit
  --merge A.json B.json ...   combine maps from several computers (Windows,
                   Linux, macOS) into one UNIFIED_MAP.md and unified JSON
"""

import argparse
import bisect
import functools
import codecs
import datetime as _dt
import glob
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # leave no __pycache__ behind
HERE = os.path.dirname(os.path.abspath(__file__))
from fieldkit import proc as fkproc  # noqa: E402
from fieldkit.aiclean import catalog as CAT  # noqa: E402

VERSION = "1.0.0"
TOOL = "AI.providers.Mapping.Discovery"

# ---------------------------------------------------------------- console
try:
    try:
        "ăîșțñè".encode(sys.stdout.encoding or "ascii")   # ro / es / it letters
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
    except (UnicodeEncodeError, LookupError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass


def say(msg=""):
    print(msg, flush=True)


# ---------------------------------------------------------------- operating system
if sys.platform.startswith("win"):
    OSK, OSNAME = "w", "windows"
elif sys.platform == "darwin":
    OSK, OSNAME = "m", "macos"
else:
    OSK, OSNAME = "l", "linux"

HOME = os.path.expanduser("~")


def _env(name, default):
    v = os.environ.get(name)
    return v if v else default


def _downloads():
    return os.path.join(HOME, "Downloads")


def _documents():
    if OSK == "w":
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                               r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders")
            v, _ = winreg.QueryValueEx(k, "Personal")
            return os.path.expandvars(v)
        except Exception:
            pass
    return os.path.join(HOME, "Documents")


def real_tokens():
    xcfg = _env("XDG_CONFIG_HOME", os.path.join(HOME, ".config"))
    xdata = _env("XDG_DATA_HOME", os.path.join(HOME, ".local", "share"))
    xcache = _env("XDG_CACHE_HOME", os.path.join(HOME, ".cache"))
    xstate = _env("XDG_STATE_HOME", os.path.join(HOME, ".local", "state"))
    t = {"HOME": HOME, "XCFG": xcfg, "XDATA": xdata, "XCACHE": xcache, "XSTATE": xstate,
         "TEMP": tempfile.gettempdir(), "DOCS": _documents(), "DL": _downloads()}
    if OSK == "w":
        appdata = _env("APPDATA", os.path.join(HOME, "AppData", "Roaming"))
        local = _env("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))
        t.update(APPDATA=appdata, LOCAL=local, CFG=appdata, DATA=local, CACHE=local, LIB="",
                 PF=_env("ProgramFiles", r"C:\Program Files"), PF86=_env("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 PD=_env("ProgramData", r"C:\ProgramData"))
    elif OSK == "m":
        lib = os.path.join(HOME, "Library")
        t.update(APPDATA="", LOCAL="", CFG=os.path.join(lib, "Application Support"),
                 DATA=os.path.join(lib, "Application Support"), CACHE=os.path.join(lib, "Caches"), LIB=lib,
                 PF="", PF86="", PD="")
    else:
        t.update(APPDATA="", LOCAL="", CFG=xcfg, DATA=xdata, CACHE=xcache, LIB="", PF="", PF86="", PD="")
    return t


TOK = real_tokens()

# How a template is shown to a reader on each system (user-agnostic form).
SHOW = {
    "w": {"HOME": "%USERPROFILE%", "APPDATA": "%APPDATA%", "LOCAL": "%LOCALAPPDATA%", "CFG": "%APPDATA%",
          "DATA": "%LOCALAPPDATA%", "CACHE": "%LOCALAPPDATA%", "XCFG": "%USERPROFILE%\\.config",
          "XDATA": "%USERPROFILE%\\.local\\share", "XCACHE": "%USERPROFILE%\\.cache", "XSTATE": "%USERPROFILE%\\.local\\state",
          "LIB": "", "PF": "%ProgramFiles%", "PF86": "%ProgramFiles(x86)%", "PD": "%ProgramData%", "TEMP": "%TEMP%",
          "DOCS": "%USERPROFILE%\\Documents", "DL": "%USERPROFILE%\\Downloads"},
    "l": {"HOME": "~", "APPDATA": "", "LOCAL": "", "CFG": "~/.config", "DATA": "~/.local/share", "CACHE": "~/.cache",
          "XCFG": "~/.config", "XDATA": "~/.local/share", "XCACHE": "~/.cache", "XSTATE": "~/.local/state", "LIB": "",
          "PF": "", "PF86": "", "PD": "", "TEMP": "/tmp", "DOCS": "~/Documents", "DL": "~/Downloads"},
    "m": {"HOME": "~", "APPDATA": "", "LOCAL": "", "CFG": "~/Library/Application Support",
          "DATA": "~/Library/Application Support", "CACHE": "~/Library/Caches", "XCFG": "~/.config",
          "XDATA": "~/.local/share", "XCACHE": "~/.cache", "XSTATE": "~/.local/state", "LIB": "~/Library",
          "PF": "", "PF86": "", "PD": "", "TEMP": "$TMPDIR", "DOCS": "~/Documents", "DL": "~/Downloads"},
}
OS_LABEL = {"w": "Windows", "l": "Linux", "m": "macOS"}
TOKEN_RX = re.compile(r"\{([A-Z0-9]+)\}")


def show_template(tpl, osk):
    def rep(m):
        return SHOW[osk].get(m.group(1), m.group(0))
    s = TOKEN_RX.sub(rep, tpl)
    return s.replace("/", "\\") if osk == "w" else s


_MOVED = None


def moved_home(path):
    """CLAUDE_CONFIG_DIR, CODEX_HOME ... move a tool's folder: look for its places there instead."""
    global _MOVED
    if _MOVED is None:
        _MOVED = []
        for tpl, var, part in getattr(CAT, "MOVED_HOMES", []):
            val = os.environ.get(var)
            base = TOKEN_RX.sub(lambda m: TOK.get(m.group(1)) or "?", tpl)
            if val and "?" not in base:
                _MOVED.append((os.path.normpath(base), os.path.normpath(os.path.join(os.path.expanduser(val), part))))
    for base, new in _MOVED:
        if os.path.normcase(path) == os.path.normcase(base) or os.path.normcase(path).startswith(os.path.normcase(base) + os.sep):
            return new + path[len(base):]
    return path


def expand(tpl):
    """Template -> list of existing real paths on this computer."""
    missing = []

    def rep(m):
        v = TOK.get(m.group(1))
        if not v:
            missing.append(m.group(1))
            return ""
        return v
    s = TOKEN_RX.sub(rep, tpl)
    if missing:
        return [], None
    s = moved_home(os.path.normpath(s))
    if any(c in s for c in "*?["):
        return sorted(set(glob.glob(s))), s
    return ([s] if os.path.lexists(s) else []), s


# Portable display of a real path ("%APPDATA%\..." / "~/...").
def _portable_pairs():
    pairs = []
    if OSK == "w":
        for env, shown in (("LOCALAPPDATA", "%LOCALAPPDATA%"), ("APPDATA", "%APPDATA%"), ("TEMP", "%TEMP%"),
                           ("ProgramData", "%ProgramData%"), ("ProgramFiles(x86)", "%ProgramFiles(x86)%"),
                           ("ProgramFiles", "%ProgramFiles%"), ("USERPROFILE", "%USERPROFILE%")):
            v = os.environ.get(env)
            if v:
                pairs.append((os.path.normcase(os.path.normpath(v)), shown))
    else:
        pairs.append((HOME, "~"))
    pairs.sort(key=lambda p: -len(p[0]))
    return pairs


PORTABLE = _portable_pairs()


def portable(path):
    np_ = os.path.normcase(os.path.normpath(path)) if OSK == "w" else path
    for pre, shown in PORTABLE:
        if np_ == pre or np_.startswith(pre + os.sep):
            return shown + path[len(pre):]
    return path


# ---------------------------------------------------------------- name matching
def compile_words(words):
    out = []
    for w in words:
        rx = w
        if rx.startswith("<"):
            rx = r"(?<![a-z0-9])" + rx[1:]
        if rx.endswith(">"):
            rx = rx[:-1] + r"(?![a-z0-9])"
        out.append(re.compile(rx, re.I))
    return out


PROV = {p["id"]: p for p in CAT.PROVIDERS}
for _p in CAT.PROVIDERS:
    _p["_rx"] = compile_words(_p["words"])


def match_name(name, kinds=None, only=None):
    """Return provider ids whose words match NAME, keeping only the most specific (longest) match."""
    best, hits = 0, []
    low = name.lower()
    for p in CAT.PROVIDERS:
        if kinds and p["kind"] not in kinds:
            continue
        if only and p["id"] not in only:
            continue
        for rx in p["_rx"]:
            m = rx.search(low)
            if m:
                n = len(m.group(0))
                if n > best:
                    best, hits = n, [p["id"]]
                elif n == best and p["id"] not in hits:
                    hits.append(p["id"])
                break
    if kinds is None:
        strong = [h for h in hits if PROV[h]["kind"] != "model"]
        if strong:
            return strong
        # a model-family word must not out-score an app/agent word in the same name
        for p in CAT.PROVIDERS:
            if p["kind"] != "model" and (not only or p["id"] in only) and any(rx.search(low) for rx in p["_rx"]):
                return [p["id"]]
    return hits


# ---------------------------------------------------------------- role of a file or folder name
ROLE_RULES = [
    ("K", r"(^|[._-])(auth|credentials?|oauth|token|secrets?|apikey|api[_-]key|keychain|cookies|id_ed25519|id_rsa)([._-]|$)|\.env$|\.pem$|\.key$|google_accounts"),
    ("D", r"\.(db|sqlite3?|vscdb|ldb|mdb|realm|pb|pbtxt|duckdb|lance)$|-(wal|shm|journal)$|leveldb|indexeddb|^databases?$|state\.vscdb"),
    ("P", r"scratch|artifact|attachment|paste-cache|tool-output|^plans?$|^todos?$|checkpoint|(^|[-_])snapshots?$|^\.?tmp$|codex-artifact-session|downloads-under-way|git-shadow|^implicit$|persistent_terminals|file-history|agent-tools|^terminals$|user-files|^\.diffs$|-cwd$"),
    ("S", r"conversation|session|chat|history|transcript|thread|^tasks?$|^brain$|messages?|^projects$|memor(y|ies)|knowledge|annotation|voice_chats|rollout|^storage$|workspacestorage|globalstorage|\.jsonl$"),
    ("M", r"^models?$|\.(gguf|safetensors|ggml|llamafile|onnx)$|^blobs$|^manifests$|^hub$|^checkpoints$"),
    ("L", r"log|crash|dump|sentry|diagnostic|telemetry|statsig|^events$|\.dmp$"),
    ("X", r"cache|gpucache|shader|^temp$|staging|blob_storage|dawn|crashpad|^pending$|videodecodestats|shared dictionary"),
    ("E", r"^extensions?$|^plugins?$|^skills$|^plugin_data$"),
    ("B", r"^bin$|\.(exe|dll|so|dylib|appimage|msi|deb|rpm|dmg|pkg)$|^resources$|^app-[0-9]|node_modules|^lib$|^packages$|updater|installer|^current$|\.app$"),
    ("C", r"setting|config|preferences|\.toml$|\.ya?ml$|\.ini$|\.plist$|mcp|^rules$|^agents$|^commands$|^hooks$|steering|local state|\.json$|\.md$|installation_id"),
]
ROLE_RX = [(r, re.compile(x, re.I)) for r, x in ROLE_RULES]
ROLE_NAMES = {"B": "program", "S": "sessions", "D": "database", "C": "config", "K": "SECRET (name only)", "L": "logs",
              "X": "cache", "P": "SCRATCHPAD / working files", "M": "models", "E": "extensions", "W": "browser storage", "R": "registry", "?": "other"}


def role_of(name):
    for r, rx in ROLE_RX:
        if rx.search(name):
            return r
    return "?"


# ---------------------------------------------------------------- filesystem helpers
def is_link(path):
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT (junction)


LONG = "\\\\?\\"            # the four characters \\?\


def ext(path):
    r"""Windows: the \\?\ form for paths near 260 characters, so any length is read (no setting needed)."""
    if OSK == "w" and len(path) >= 240 and not path.startswith(LONG):
        p = os.path.abspath(path)
        return LONG + "UNC\\" + p[2:] if p.startswith("\\\\") else LONG + p
    return path


def safe_scandir(path):
    try:
        with os.scandir(ext(path)) as it:
            return list(it)
    except (OSError, ValueError):
        return []


# Data stores worth listing one by one: SQLite (+WAL/SHM/journal), VS Code state.vscdb, DuckDB, Realm, LMDB,
# protobuf conversation files, JSONL transcripts, and LevelDB/IndexedDB folders (summed per folder).
DB_FILE_RX = re.compile(r"\.(db|sqlite3?|vscdb|duckdb|realm|mdb|pb|jsonl|vscdb\.backup)$|-(wal|shm|journal)$", re.I)
LEVELDB_RX = re.compile(r"\.ldb$|^manifest-[0-9]+$|^[0-9]+\.log$", re.I)


def measure(path, budget_s=6.0, max_entries=400000, stores=None):
    """Size, file count and newest change time. Stops early on big trees (then 'at least')."""
    try:
        st = os.lstat(ext(path))
    except OSError:
        return None
    if not stat.S_ISDIR(st.st_mode) or is_link(path):
        return {"bytes": st.st_size, "files": 1, "newest": st.st_mtime, "complete": True}
    total, files, newest, n = 0, 0, st.st_mtime, 0
    stack, t0, complete = [path], time.monotonic(), True
    while stack:
        d = stack.pop()
        for e in safe_scandir(d):
            n += 1
            try:
                if e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False):
                    # the folder entry already says if it is a junction: no second question to the disk
                    if not getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400:
                        stack.append(e.path)
                    continue
                s = e.stat(follow_symlinks=False)
                total += s.st_size
                files += 1
                if stores is not None:
                    if DB_FILE_RX.search(e.name):
                        stores[e.path] = (s.st_size, s.st_mtime, "file")
                    elif LEVELDB_RX.search(e.name):
                        old = stores.get(d, (0, 0, "leveldb"))
                        stores[d] = (old[0] + s.st_size, max(old[1], s.st_mtime), "leveldb")
                if s.st_mtime > newest:
                    newest = s.st_mtime
            except OSError:
                continue
        if n > max_entries or time.monotonic() - t0 > budget_s:
            complete = False
            break
    return {"bytes": total, "files": files, "newest": newest, "complete": complete}


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0
    return str(n)


def day(ts):
    try:
        return _dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    except Exception:
        return "?"


def children(path, limit=80):
    out = []
    ents = safe_scandir(path)
    ents.sort(key=lambda e: (not _isdir(e), e.name.lower()))
    for e in ents[:limit]:
        d = _isdir(e)
        size = None
        if not d:
            try:
                size = e.stat(follow_symlinks=False).st_size
            except OSError:
                pass
        out.append({"name": e.name, "dir": d, "role": role_of(e.name), "bytes": size})
    return out, max(0, len(ents) - limit)


def _isdir(e):
    try:
        return e.is_dir(follow_symlinks=False)
    except OSError:
        return False


# ---------------------------------------------------------------- results
class Result(object):
    def __init__(self):
        self.found = {pid: {} for pid in PROV}      # pid -> {realpath: info}
        self.registry = {pid: [] for pid in PROV}   # pid -> [ {where, name, detail, kind} ]
        self.install = {pid: [] for pid in PROV}    # evidence the program is installed now
        self.past = {pid: [] for pid in PROV}       # evidence it was used/installed before
        self.env = {pid: [] for pid in PROV}
        self.history = {pid: 0 for pid in PROV}
        self.projects = {pid: [] for pid in PROV}
        self.project_counts = {pid: 0 for pid in PROV}
        self.project_scratch = []                   # [(pid or "unknown", path)]
        self.project_scratch_info = []
        self.stores = {pid: {} for pid in PROV}    # pid -> {path: (bytes, mtime, kind)}  databases + transcripts

    def add(self, pid, path, role, source, template=None):
        f = self.found[pid]
        key = os.path.normcase(os.path.normpath(path)) if OSK == "w" else os.path.normpath(path)
        for k, v in f.items():
            if (os.path.normcase(k) if OSK == "w" else k) == key:
                if template and not v.get("template"):
                    v["template"] = template
                return v
        info = {"path": os.path.normpath(path), "role": role, "source": source, "template": template}
        f[os.path.normpath(path)] = info
        transient = any(_under(path, TOK.get(k)) for k in ("TEMP", "DL", "DOCS")) or _under(path, os.path.join(HOME, "Desktop"))
        updater = re.search(r"(?i)[-_. ]updater$", os.path.basename(os.path.normpath(path))) is not None
        if (transient or updater) and role == "B":
            # an installer or unpacked copy in Downloads/Temp, or an updater's folder of downloaded installers,
            # is not an installation: the program itself may be long gone
            info["role"] = "X"
        elif role == "B" or source in ("extension", "package"):
            self.install[pid].append("%s: %s" % ("extension" if source == "extension" else "program folder", portable(path)))
        return info


@functools.lru_cache(maxsize=1 << 18)
def norm(path):
    """One spelling per place (case on Windows, slashes, dots): computed once per path, then remembered."""
    return os.path.normcase(os.path.normpath(path))


def _under(path, root):
    if not root:
        return False
    return norm(path).startswith(norm(root) + os.sep)


class Tree:
    """A set of places that answers 'is this path at or inside one of them?' and 'which of them lie inside
    this path?' in a few steps, however many places it holds (no pair-by-pair comparing)."""

    def __init__(self, paths=()):
        self.keys = set()
        self.order = []
        for p in paths:
            self.add(p)

    def add(self, path):
        n = norm(path)
        if n not in self.keys:
            self.keys.add(n)
            bisect.insort(self.order, n)

    def covers(self, path):
        """PATH is one of the places, or inside one."""
        n = norm(path)
        while True:
            if n in self.keys:
                return True
            up = os.path.dirname(n)
            if up == n:
                return False
            n = up

    def inside(self, path):
        """The places strictly inside PATH."""
        b = norm(path) + os.sep
        i = bisect.bisect_left(self.order, b)
        out = []
        while i < len(self.order) and self.order[i].startswith(b):
            out.append(self.order[i])
            i += 1
        return out


R = Result()


def selected(pid):
    return ONLY is None or pid in ONLY


# ---------------------------------------------------------------- step 1: catalog paths
def step_catalog():
    for p in CAT.PROVIDERS:
        if not selected(p["id"]):
            continue
        for osm, role, tpl in p["paths"]:
            if OSK not in osm:
                continue
            hits, _ = expand(tpl)
            for h in hits:
                R.add(p["id"], h, role, "catalog", tpl)
    for pid, rows in getattr(CAT, "SCRATCH", {}).items():
        if pid not in PROV or not selected(pid):
            continue
        for osm, tpl in rows:
            if OSK in osm:
                for h in expand(tpl)[0]:
                    R.add(pid, h, "P", "catalog", tpl)["role"] = "P"


# ---------------------------------------------------------------- step 2: editor extensions
def step_extensions():
    ext_owner = {}
    for p in CAT.PROVIDERS:
        for x in p["ext"]:
            ext_owner[x.lower()] = p["id"]
    roots = []
    for cfgname, dot in CAT.VSCODE_HOSTS:
        roots.append(("ext", os.path.join(HOME, dot, "extensions"), cfgname))
        base = os.path.join(TOK["CFG"], cfgname) if TOK.get("CFG") else None
        if OSK == "l":
            base = os.path.join(TOK["XCFG"], cfgname)
        if base:
            roots.append(("gs", os.path.join(base, "User", "globalStorage"), cfgname))
    for kind, root, host in roots:
        for e in safe_scandir(root):
            low = e.name.lower()
            pid = None
            for x, owner in ext_owner.items():
                if low == x or low.startswith(x + "-"):
                    pid = owner
                    break
            if pid is None:
                ids = match_name(low, kinds={"ext", "agent", "ide", "runner", "model"})
                pid = ids[0] if ids else None
            if pid and selected(pid):
                role = "E" if kind == "ext" else "S"
                info = R.add(pid, e.path, role, "extension" if kind == "ext" else "catalog")
                info["host"] = host
                if kind == "gs":
                    for pat in getattr(CAT, "EXT_SCRATCH", []):
                        for h in glob.glob(os.path.join(glob.escape(e.path), pat)):
                            n = R.add(pid, h, "P", "extension")
                            n["host"], n["role"] = host, "P"
    # JetBrains plugins
    jb = {"w": [os.path.join(TOK.get("APPDATA", ""), "JetBrains")], "l": [os.path.join(TOK["XDATA"], "JetBrains"), os.path.join(TOK["XCFG"], "JetBrains")],
          "m": [os.path.join(TOK.get("LIB", ""), "Application Support", "JetBrains")]}[OSK]
    for root in jb:
        for ide in safe_scandir(root):
            for sub in ("plugins", ""):
                for e in safe_scandir(os.path.join(ide.path, sub) if sub else ide.path):
                    ids = match_name(e.name, kinds={"ext", "agent", "ide"})
                    for pid in ids:
                        if selected(pid):
                            info = R.add(pid, e.path, "E", "extension")
                            info["host"] = "JetBrains " + ide.name


# ---------------------------------------------------------------- step 3: name sweep
def step_sweep():
    roots = list(CAT.SWEEP_ROOTS)
    if OSK == "m":
        roots.append(("m", "/var/db/receipts", 1))
    seen = set()
    for osm, tpl, depth in roots:
        if OSK not in osm:
            continue
        hits, _ = expand(tpl)
        for root in hits:
            _sweep(root, depth, seen, past=("Prefetch" in root or "Start Menu" in root or "receipts" in root or "CrashDumps" in root))


SKIP_SWEEP = {"node_modules", ".git", "windows", "$recycle.bin", "system volume information", "winsxs"}


def _sweep(root, depth, seen, past=False):
    for e in safe_scandir(root):
        key = e.path.lower() if OSK == "w" else e.path
        if key in seen:
            continue
        seen.add(key)
        ids = [i for i in match_name(e.name) if selected(i)]
        owner = _owner_of(e.path) if ids else None
        for pid in ids:
            if owner:  # already inside another tool's folder: a file there belongs to that tool
                continue
            if past:
                R.past[pid].append(_past_label(e.path))
                continue
            role = role_of(e.name)
            if _is_program_root(root):
                role = "B"
            elif _under(e.path, TOK.get("TEMP")):
                role = "P"
            elif role == "?":
                role = "S" if _isdir(e) else "C"
            R.add(pid, e.path, role, "sweep")
        if depth > 1 and _isdir(e) and not is_link(e.path) and e.name.lower() not in SKIP_SWEEP:
            _sweep(e.path, depth - 1, seen, past)


def _is_program_root(root):
    progs = [TOK.get("PF"), TOK.get("PF86"), os.path.join(TOK.get("LOCAL") or "/nonexistent", "Programs"),
             os.path.join(HOME, "scoop", "apps"), "/Applications", os.path.join(HOME, "Applications"), "/opt", "/snap",
             "/var/lib/flatpak/app", "/opt/homebrew/Cellar", "/opt/homebrew/Caskroom", "/usr/local/Cellar",
             os.path.join(TOK.get("LOCAL") or "/nonexistent", "Microsoft", "WinGet", "Packages")]
    r = os.path.normcase(os.path.normpath(root))
    return any(p and r == os.path.normcase(os.path.normpath(p)) for p in progs) or "node_modules" in r or "pipx" in r         or r.endswith(os.path.normcase(os.sep + os.path.join("uv", "tools")))


def _past_label(path):
    low = path.lower()
    if "prefetch" in low:
        return "Windows Prefetch shows it was run: " + os.path.basename(path)
    if "start menu" in low:
        return "Start Menu shortcut: " + portable(path)
    if "receipts" in low:
        return "macOS install receipt: " + os.path.basename(path)
    if "crashdumps" in low:
        return "crash dump: " + portable(path)
    return portable(path)


def _owner_of(path):
    for pid in R.found:
        if _inside_found(pid, path):
            return pid
    return None


def _inside_found(pid, path):
    a = os.path.normcase(os.path.normpath(path))
    for k in R.found[pid]:
        b = os.path.normcase(k)
        if a == b or a.startswith(b + os.sep):
            return True
    return False


# ---------------------------------------------------------------- step 4: model weights
def step_models():
    stores = []
    for osm, tpl in CAT.MODEL_STORES:
        if OSK in osm:
            stores.extend(expand(tpl)[0])
    for var in ("OLLAMA_MODELS", "HF_HOME", "HUGGINGFACE_HUB_CACHE", "LLAMA_CACHE", "LMSTUDIO_HOME"):
        v = os.environ.get(var)
        if v and os.path.isdir(v):
            stores.append(v)
    kinds = {"model", "runner"}
    t0 = time.monotonic()
    for store in stores:
        stack = [(store, 0)]
        n = 0
        while stack and n < 20000 and time.monotonic() - t0 < 60:
            d, lvl = stack.pop()
            for e in safe_scandir(d):
                n += 1
                isd = _isdir(e)
                low = e.name.lower()
                is_model_file = (not isd) and low.endswith(CAT.MODEL_FILE_EXT)
                if isd or is_model_file:
                    ids = [i for i in match_name(e.name, kinds={"model"}) if selected(i)]
                    for pid in ids:
                        if not _inside_found(pid, e.path):
                            info = R.add(pid, e.path, "M", "model-store")
                            info["store"] = portable(store)
                if isd and lvl < 4 and not is_link(e.path) and e.name not in ("blobs",):
                    stack.append((e.path, lvl + 1))


# ---------------------------------------------------------------- step 5: browser storage of web products
def step_browsers():
    origin_owner = []
    for p in CAT.PROVIDERS:
        for o in p["origins"]:
            origin_owner.append((o.lower(), p["id"]))
    origin_owner.sort(key=lambda x: -len(x[0]))
    profiles = []
    for osm, tpl in CAT.CHROMIUM_ROOTS:
        if OSK not in osm:
            continue
        for root in expand(tpl)[0]:
            cands = [root] + [e.path for e in safe_scandir(root) if _isdir(e)]
            for prof in cands:
                for sub in ("IndexedDB", "File System", "Storage/ext", "Service Worker/ScriptCache"):
                    pth = os.path.join(prof, sub)
                    if os.path.isdir(pth):
                        profiles.append(("chromium", pth))
    for osm, tpl in CAT.FIREFOX_ROOTS:
        if OSK not in osm:
            continue
        for root in expand(tpl)[0]:
            for prof in safe_scandir(root):
                pth = os.path.join(prof.path, "storage", "default")
                if os.path.isdir(pth):
                    profiles.append(("firefox", pth))
    for kind, store in profiles:
        for e in safe_scandir(store):
            low = e.name.lower()
            origin = low.replace("https+++", "").replace("http+++", "") if kind == "firefox" else re.sub(r"^https?_", "", low)
            for o, pid in origin_owner:
                host = o.split("_")[0].split("/")[0]
                if origin.startswith(host) or origin.startswith("www." + host) or ("." + host) in origin.split("_")[0]:
                    if selected(pid):
                        info = R.add(pid, e.path, "W", "browser")
                        info["browser"] = portable(os.path.dirname(store))
                    break


# ---------------------------------------------------------------- step 6: registry / packages
def step_registry():
    if OSK != "w":
        return
    try:
        import winreg as W
    except ImportError:
        return
    hk = {"HKCU": W.HKEY_CURRENT_USER, "HKLM": W.HKEY_LOCAL_MACHINE}
    if USER_SID:  # elevated by another admin account: read the clicking user's own hive
        try:
            hk["HKCU"] = W.OpenKey(W.HKEY_USERS, USER_SID)
        except OSError:
            say("        (that user's registry is not loaded; their HKCU part is skipped)")

    def subkeys(h, path):
        try:
            k = W.OpenKey(hk[h], path)
        except OSError:
            return []
        out, i = [], 0
        while True:
            try:
                out.append(W.EnumKey(k, i))
            except OSError:
                break
            i += 1
        return out

    def values(h, path):
        try:
            k = W.OpenKey(hk[h], path)
        except OSError:
            return []
        out, i = [], 0
        while True:
            try:
                n, d, _t = W.EnumValue(k, i)
                out.append((n, d))
            except OSError:
                break
            i += 1
        return out

    def val(h, path, name):
        try:
            k = W.OpenKey(hk[h], path)
            return W.QueryValueEx(k, name)[0]
        except OSError:
            return None

    def note(pid, where, detail, kind):
        if selected(pid):
            R.registry[pid].append({"where": where, "detail": detail, "kind": kind})

    # Uninstall entries: what Windows thinks is installed (or was, if the files are gone)
    for h, base in (("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                    ("HKLM", r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                    ("HKLM", r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")):
        for sk in subkeys(h, base):
            p = base + "\\" + sk
            name = val(h, p, "DisplayName") or ""
            pub = val(h, p, "Publisher") or ""
            ids = match_name(name or sk) or match_name(sk)
            if not ids and pub:
                ids = match_name(pub, kinds={"ide", "agent", "app", "runner"})
            for pid in ids:
                loc = val(h, p, "InstallLocation") or ""
                ver = val(h, p, "DisplayVersion") or ""
                idate = val(h, p, "InstallDate") or ""
                exists = bool(loc) and os.path.exists(os.path.expandvars(loc))
                detail = "%s %s%s%s" % (name or sk, ver, (" installed " + str(idate)) if idate else "",
                                        (" at " + portable(os.path.expandvars(loc))) if loc else "")
                note(pid, "%s\\%s" % (h, p), detail, "uninstall-entry")
                if selected(pid):
                    if exists or not loc:
                        R.install[pid].append("Windows uninstall entry: " + detail.strip())
                    else:
                        R.past[pid].append("uninstall entry left, files gone: " + detail.strip())
    # Vendor keys under Software (two levels)
    for h, base in (("HKCU", "Software"), ("HKLM", "Software"), ("HKLM", r"Software\WOW6432Node")):
        for vendor in subkeys(h, base):
            if vendor.lower() in ("classes", "microsoft", "wow6432node", "policies"):
                continue
            for pid in match_name(vendor):
                note(pid, "%s\\%s\\%s" % (h, base, vendor), "vendor key", "software-key")
            for prod in subkeys(h, base + "\\" + vendor):
                for pid in match_name(prod):
                    note(pid, "%s\\%s\\%s\\%s" % (h, base, vendor, prod), "product key", "software-key")
    # URL handlers and file associations (cursor://, kiro://, claude://, vscode extensions ...)
    for name in subkeys("HKCU", r"Software\Classes"):
        if name.startswith("."):
            continue
        ids = match_name(name)
        if ids:
            is_url = val("HKCU", "Software\\Classes\\" + name, "URL Protocol") is not None
            for pid in ids:
                note(pid, "HKCU\\Software\\Classes\\" + name, "URL handler (%s://)" % name if is_url else "file/class registration",
                     "class")
    # Start-up entries
    for h in ("HKCU", "HKLM"):
        for runkey in (r"Software\Microsoft\Windows\CurrentVersion\Run", r"Software\Microsoft\Windows\CurrentVersion\RunOnce"):
            for n, d in values(h, runkey):
                for pid in match_name(n) or match_name(str(d)):
                    note(pid, "%s\\%s" % (h, runkey), "starts with Windows: %s" % n, "autostart")
    # App Paths
    for h in ("HKCU", "HKLM"):
        base = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
        for sk in subkeys(h, base):
            for pid in match_name(sk):
                note(pid, "%s\\%s\\%s" % (h, base, sk), "App Paths entry", "app-path")
    # Store / MSIX packages
    base = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
    for sk in subkeys("HKCU", base):
        for pid in match_name(sk):
            note(pid, "HKCU\\" + base + "\\" + sk, "Microsoft Store package", "msix")
            if selected(pid):
                R.install[pid].append("Store package: " + sk)
    # Services
    for sk in subkeys("HKLM", r"SYSTEM\CurrentControlSet\Services"):
        for pid in match_name(sk):
            note(pid, r"HKLM\SYSTEM\CurrentControlSet\Services" + "\\" + sk, "Windows service", "service")
    # Past execution: MuiCache, Compatibility Assistant, UserAssist (ROT13), firewall rules
    for n, _d in values("HKCU", r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache"):
        exe = re.sub(r"\.(FriendlyAppName|ApplicationCompany)$", "", n)
        for pid in match_name(os.path.basename(exe)):
            if selected(pid):
                R.past[pid].append("MuiCache (program was run): " + portable(exe))
    for n, _d in values("HKCU", r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store"):
        for pid in match_name(os.path.basename(n)):
            if selected(pid):
                R.past[pid].append("Compatibility Assistant (program was run): " + portable(n))
    ua = r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist"
    for guid in subkeys("HKCU", ua):
        for n, _d in values("HKCU", ua + "\\" + guid + r"\Count"):
            dec = codecs.decode(n, "rot13")
            for pid in match_name(os.path.basename(dec.replace("\\", "/"))):
                if selected(pid):
                    R.past[pid].append("UserAssist (launched from Start/Explorer): " + portable(dec))
    for n, d in values("HKLM", r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"):
        m = re.search(r"App=([^|]+)", str(d))
        if m:
            for pid in match_name(os.path.basename(m.group(1))):
                if selected(pid):
                    R.past[pid].append("firewall rule for: " + portable(os.path.expandvars(m.group(1))))
    for pid in PROV:
        R.past[pid] = sorted(set(R.past[pid]))[:40]


def step_packages():
    if OSK == "l":
        try:
            with open("/var/lib/dpkg/status", encoding="utf-8", errors="replace") as fh:
                pkg = None
                for line in fh:
                    if line.startswith("Package: "):
                        pkg = line[9:].strip()
                    elif line.startswith("Status: ") and pkg and "installed" in line and "not-installed" not in line:
                        for pid in match_name(pkg):
                            if selected(pid):
                                R.install[pid].append("Debian package installed: " + pkg)
                    elif line.startswith("Status: ") and pkg and "config-files" in line:
                        for pid in match_name(pkg):
                            if selected(pid):
                                R.past[pid].append("Debian package removed, config left: " + pkg)
        except OSError:
            pass
        for e in safe_scandir("/var/lib/pacman/local"):
            for pid in match_name(e.name):
                if selected(pid):
                    R.install[pid].append("pacman package: " + e.name)
        if shutil.which("rpm"):
            try:
                out = fkproc.run(["rpm", "-qa", "--qf", "%{NAME}\\n"], capture_output=True, text=True, timeout=30, moving=True).stdout
                for pkg in out.split():
                    for pid in match_name(pkg):
                        if selected(pid):
                            R.install[pid].append("rpm package: " + pkg)
            except Exception:
                pass


# ---------------------------------------------------------------- step 7: commands on PATH, env vars, shell history
def step_path_env_history():
    for p in CAT.PROVIDERS:
        if not selected(p["id"]):
            continue
        for exe in p["exe"]:
            w = shutil.which(exe)
            if w:
                R.install[p["id"]].append("command on PATH: %s -> %s" % (exe, portable(w)))
                if not _inside_found(p["id"], w):
                    R.add(p["id"], w, "B", "path")
        for var in p["env"]:
            if var in os.environ:
                R.env[p["id"]].append(var)
    # shell history: COUNT mentions of install commands only (no lines are copied)
    hist = [os.path.join(HOME, n) for n in (".bash_history", ".zsh_history", ".local/share/fish/fish_history", ".history")]
    if OSK == "w":
        hist.append(os.path.join(TOK["APPDATA"], "Microsoft", "Windows", "PowerShell", "PSReadLine", "ConsoleHost_history.txt"))
    needles = []
    for p in CAT.PROVIDERS:
        for pk in p["npm"] + p["pip"]:
            if len(pk) >= 4:
                needles.append((pk.lower(), p["id"]))
        for exe in p["exe"]:
            if len(exe) >= 4:
                needles.append((exe.lower() + " ", p["id"]))
    for h in hist:
        try:
            with open(h, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    low = line.lower()
                    if "install" not in low and "uninstall" not in low and "remove" not in low:
                        continue
                    for nd, pid in needles:
                        if nd in low and selected(pid):
                            R.history[pid] += 1
        except OSError:
            continue


# ---------------------------------------------------------------- step 8: project folders
def step_projects(budget_s=45):
    t0 = time.monotonic()
    roots = []
    for tpl in CAT.PROJECT_ROOTS:
        roots.extend(expand(tpl)[0])
    seen = set()
    skip = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "build", "target", ".cache", "site-packages",
            "worktrees", ".tox", "AppData", "Library"}
    stack = [(r, 0) for r in sorted(set(roots))]
    while stack and time.monotonic() - t0 < budget_s:
        d, lvl = stack.pop()
        key = os.path.normcase(d)
        if key in seen:
            continue
        seen.add(key)
        ents = safe_scandir(d)
        names = {e.name: e for e in ents}
        for ps in getattr(CAT, "PROJECT_SCRATCH", []):
            if ps.split("/")[0] in names and len(R.project_scratch) < 300:
                full = os.path.join(d, *ps.split("/"))
                if os.path.isdir(full):
                    R.project_scratch.append((CAT.PROJECT_MARKERS.get(ps.split("/")[0], "unknown"), full))
        for marker, pid in CAT.PROJECT_MARKERS.items():
            first = marker.split("/")[0]
            if first in names and selected(pid) and pid in PROV:
                if "/" in marker and not os.path.exists(os.path.join(d, marker)):
                    continue
                R.project_counts[pid] += 1
                if len(R.projects[pid]) < 25:
                    R.projects[pid].append(portable(os.path.join(d, marker)))
        if lvl < 4:
            for e in ents:
                if _isdir(e) and e.name not in skip and not is_link(e.path):
                    stack.append((e.path, lvl + 1))


# ---------------------------------------------------------------- step 9: sizes and listings
def step_measure(quick, budget_s=420):
    t0 = time.monotonic()
    for pid, f in R.found.items():
        for path, info in f.items():
            if time.monotonic() - t0 > budget_s or quick:
                info["measured"] = False
            else:
                stores = {}
                m = measure(path, stores=stores)
                if m:
                    info.update(m)
                    info["measured"] = True
                    for sp, v in stores.items():
                        R.stores[pid][sp] = v
            if os.path.isdir(path) and not is_link(path):
                info["children"], info["more"] = children(path)
            info["is_dir"] = os.path.isdir(path)
    # scratch folders spotted inside found folders (e.g. .../antigravity-cli/scratch)
    for pid, f in R.found.items():
        for path, info in list(f.items()):
            for c in info.get("children") or []:
                sub = os.path.join(path, c["name"])
                if c["role"] == "P" and sub not in f and info.get("role") != "B":
                    n = R.add(pid, sub, "P", "inside " + os.path.basename(path))
                    n["role"] = "P"
                    if not quick and time.monotonic() - t0 < budget_s + 120:
                        m = measure(sub)
                        if m:
                            n.update(m)
                            n["measured"] = True
                    n["is_dir"] = os.path.isdir(sub)
                    if n["is_dir"]:
                        n["children"], n["more"] = children(sub)
    for pid, path in R.project_scratch:
        m = measure(path, budget_s=0.5, max_entries=20000) if not quick else None
        R.project_scratch_info.append((pid, path, m))


# ---------------------------------------------------------------- status
def status_of(pid):
    if R.install[pid]:
        return "PRESENT"
    if R.found[pid] or R.registry[pid] or R.past[pid] or R.project_counts[pid] or R.history[pid] or R.env[pid]:
        return "LEFTOVER"
    return "NOT FOUND"


def reasons(pid):
    r = []
    if R.install[pid]:
        r.append("installed")
    srcs = set(i["source"] for i in R.found[pid].values())
    if srcs - {"browser", "model-store"}:
        r.append("files")
    if "model-store" in srcs:
        r.append("model weights")
    if "browser" in srcs:
        r.append("browser")
    if R.registry[pid]:
        r.append("registry")
    if R.past[pid]:
        r.append("ran before")
    if R.project_counts[pid]:
        r.append("project files")
    if R.env[pid]:
        r.append("env vars")
    if R.history[pid]:
        r.append("shell history")
    return ", ".join(r)


def last_used(pid):
    ts = [i.get("newest") for i in R.found[pid].values() if i.get("newest")]
    return day(max(ts)) if ts else ""


def total_bytes(pid):
    # count only top-level found paths (not ones nested inside another found path)
    keys = sorted(R.found[pid], key=len)
    tops = []
    for k in keys:
        if not any(os.path.normcase(k).startswith(os.path.normcase(t) + os.sep) for t in tops):
            tops.append(k)
    return sum(R.found[pid][k].get("bytes", 0) or 0 for k in tops), all(R.found[pid][k].get("complete", True) for k in tops)


# ---------------------------------------------------------------- writing
LEGEND = ("Roles: B program  S sessions/conversations  D database  C config  K SECRET (name only, never opened)\n"
          "       P SCRATCHPAD/working files (plans, todos, checkpoints, artifacts, temp scripts)\n"
          "       L logs  X cache  M models  E extension/plugin  W browser storage  ? other\n"
          "Lines: d----- = folder, -a---- = file (same as a Windows dir listing)")


def write_provider(pid, out_dir, stamp):
    p = PROV[pid]
    st = status_of(pid)
    L = []
    bar = "#" * 78
    L.append(bar)
    L.append("# %s" % p["name"])
    L.append("# id: %s   kind: %s   status on this %s computer: %s" % (pid, p["kind"], OS_LABEL[OSK], st))
    if st == "PRESENT":
        L.append("# PRESENT = installed now.")
    elif st == "LEFTOVER":
        L.append("# LEFTOVER = traces found, but no sign the program is still installed (or it is web-only).")
    else:
        L.append("# NOT FOUND = nothing here. Below: where it WOULD be if installed.")
    if p.get("speculative"):
        L.append("# NOTE: no published file layout - listed places follow industry conventions.")
    if p["note"]:
        L.append("# " + p["note"])
    L.append("# scanned %s by %s %s" % (stamp, TOOL, VERSION))
    L.append(bar)
    L.append(LEGEND)
    L.append("")
    if R.install[pid]:
        L.append("--- WHY IT COUNTS AS INSTALLED ---")
        for x in sorted(set(R.install[pid])):
            L.append("  + " + x)
        L.append("")
    if R.found[pid]:
        b, complete = total_bytes(pid)
        L.append("--- FOUND ON THIS COMPUTER (%d places, %s%s, last change %s) ---"
                 % (len(R.found[pid]), "" if complete else "at least ", human(b), last_used(pid) or "?"))
        for path in sorted(R.found[pid], key=lambda s: s.lower()):
            info = R.found[pid][path]
            extra = []
            if info.get("measured"):
                extra.append(("" if info.get("complete") else ">= ") + human(info.get("bytes", 0)))
                extra.append("%d files" % info.get("files", 0))
                extra.append("changed " + day(info.get("newest", 0)))
            for k in ("host", "browser", "store"):
                if info.get(k):
                    extra.append("%s: %s" % (k, info[k]))
            extra.append("found by " + info["source"])
            L.append("=== %s   [%s] %s" % (path, info["role"], ROLE_NAMES.get(info["role"], "")))
            L.append("    portable: %s   (%s)" % (portable(path), ", ".join(extra)))
            if info.get("is_dir"):
                kids = info.get("children") or []
                if not kids:
                    L.append("    (empty)")
                for c in kids:
                    flag = "d-----" if c["dir"] else "-a----"
                    size = "" if c["dir"] or c["bytes"] is None else "  " + human(c["bytes"])
                    L.append("%s   %-44s [%s]%s" % (flag, c["name"], c["role"], size))
                if info.get("more"):
                    L.append("    ... and %d more" % info["more"])
        L.append("")
    if R.registry[pid]:
        L.append("--- WINDOWS REGISTRY ---")
        for r in R.registry[pid][:80]:
            L.append("  [%s] %s  -- %s" % (r["kind"], r["where"], r["detail"]))
        L.append("")
    if R.past[pid]:
        L.append("--- EVIDENCE IT WAS USED OR INSTALLED BEFORE ---")
        for x in R.past[pid]:
            L.append("  * " + x)
        L.append("")
    if R.env[pid]:
        L.append("--- ENVIRONMENT VARIABLES SET (names only, values never read) ---")
        L.append("  " + ", ".join(R.env[pid]))
        L.append("")
    if R.history[pid]:
        L.append("--- SHELL HISTORY ---")
        L.append("  %d install/uninstall command(s) mention it (lines not copied)." % R.history[pid])
        L.append("")
    if R.project_counts[pid]:
        L.append("--- PROJECT FOLDERS WITH ITS FILES (%d; first %d shown) ---" % (R.project_counts[pid], len(R.projects[pid])))
        for x in R.projects[pid]:
            L.append("  " + x)
        L.append("")
    L.extend(known_locations(p, mark=True))
    scr = getattr(CAT, "SCRATCH", {}).get(pid, [])
    if scr:
        L.append("  scratchpads (role P):")
        for osm, tpl in scr:
            for o in osm:
                L.append("    [%s] %s" % (OS_LABEL[o], show_template(tpl, o)))
    with open(os.path.join(out_dir, "%s_paths.txt" % pid), "w", encoding="utf-8-sig") as fh:
        fh.write("\n".join(L) + "\n")


def known_locations(p, mark=False):
    L = ["--- KNOWN LOCATIONS ON EVERY SYSTEM (catalog) ---"]
    for osk in "wlm":
        rows = [(role, tpl) for osm, role, tpl in p["paths"] if osk in osm]
        if p["ext"]:
            rows += [("E", "%s/extensions/%s-<version>" % ("{HOME}/.vscode", x)) for x in p["ext"]]
            cfg = {"w": "{APPDATA}", "l": "{XCFG}", "m": "{LIB}/Application Support"}[osk]
            rows += [("S", "%s/Code/User/globalStorage/%s" % (cfg, x)) for x in p["ext"]]
        if not rows:
            continue
        L.append("[%s]" % OS_LABEL[osk])
        for role, tpl in rows:
            mk = ""
            if mark and osk == OSK:
                mk = "FOUND  " if expand(tpl)[0] else "missing"
            L.append("  %s [%s] %s" % (mk, role, show_template(tpl, osk)) if mark and osk == OSK else "  [%s] %s" % (role, show_template(tpl, osk)))
    if p["ext"]:
        L.append("  (extension data: same folder names under every VS Code fork: Cursor, Windsurf, Kiro, Trae, Antigravity, VSCodium ...)")
        L.append("  extension ids: " + ", ".join(p["ext"]))
    if p["exe"]:
        L.append("  commands: " + ", ".join(p["exe"]))
    if p["npm"] or p["pip"]:
        L.append("  packages: " + ", ".join(["npm " + x for x in p["npm"]] + ["pip " + x for x in p["pip"]]))
    if p["env"]:
        L.append("  environment variables: " + ", ".join(p["env"]))
    if p["origins"]:
        L.append("  web (browser storage): " + ", ".join(p["origins"]))
    return L


def write_index(out_dir, stamp, elapsed):
    order = {"PRESENT": 0, "LEFTOVER": 1, "NOT FOUND": 2}
    ids = sorted([i for i in PROV if selected(i)], key=lambda i: (order[status_of(i)], PROV[i]["kind"], i))
    counts = {k: sum(1 for i in ids if status_of(i) == k) for k in order}
    L = ["AI PROVIDERS ON THIS %s COMPUTER - %s" % (OS_LABEL[OSK].upper(), stamp),
         "Made by %s %s in %d seconds. Read-only scan: nothing was changed or sent." % (TOOL, VERSION, elapsed),
         "",
         "  %d installed now (PRESENT)" % counts["PRESENT"],
         "  %d with traces left (LEFTOVER)" % counts["LEFTOVER"],
         "  %d not on this computer (NOT FOUND - their files list where they would be)" % counts["NOT FOUND"],
         "",
         "Open <id>_paths.txt for the full map of one provider.",
         "Models (AI) should read AI_PATHS_FOR_MODELS.md or ai_providers_map.json instead of searching the disk.",
         "",
         "%-10s %-20s %-7s %10s %-11s %-44s %s" % ("STATUS", "ID", "KIND", "SIZE", "LAST USED", "NAME", "WHY"),
         "-" * 140]
    for i in ids:
        b, complete = total_bytes(i)
        size = ("" if complete else ">=") + human(b) if R.found[i] else ""
        L.append("%-10s %-20s %-7s %10s %-11s %-44s %s" % (status_of(i), i, PROV[i]["kind"], size, last_used(i), PROV[i]["name"][:44], reasons(i)))
    with open(os.path.join(out_dir, "INDEX.txt"), "w", encoding="utf-8-sig") as fh:
        fh.write("\n".join(L) + "\n")
    return counts


def to_json(stamp):
    data = {"tool": TOOL, "version": VERSION, "os": OSNAME, "scanned": stamp, "providers": []}
    for pid in PROV:
        if not selected(pid):
            continue
        p = PROV[pid]
        found = []
        for path, info in sorted(R.found[pid].items()):
            found.append({"path": path, "portable": portable(path), "role": info["role"], "source": info["source"],
                          "template": info.get("template"), "bytes": info.get("bytes"), "files": info.get("files"),
                          "newest": day(info["newest"]) if info.get("newest") else None,
                          "children": [c["name"] + ("/" if c["dir"] else "") for c in (info.get("children") or [])]})
        data["providers"].append({
            "id": pid, "name": p["name"], "kind": p["kind"], "status": status_of(pid), "speculative": p["speculative"],
            "note": p["note"], "found": found, "installed_because": sorted(set(R.install[pid])),
            "registry": R.registry[pid], "past_evidence": R.past[pid], "env_vars_set": R.env[pid],
            "history_mentions": R.history[pid], "project_markers": R.projects[pid], "project_marker_count": R.project_counts[pid],
            "known": {OS_LABEL[o]: [{"role": r, "path": show_template(t, o)} for m, r, t in p["paths"] if o in m] for o in "wlm"},
            "stores": [{"path": k, "portable": portable(k), "bytes": v[0], "changed": day(v[1]), "kind": v[2]}
                       for k, v in sorted(R.stores[pid].items(), key=lambda r: -r[1][0])],
            "ext": p["ext"], "exe": p["exe"], "npm": p["npm"], "pip": p["pip"], "env": p["env"], "origins": p["origins"]})
    return data


def write_for_models(out_dir, stamp):
    L = ["# AI provider paths on this %s computer (%s)" % (OS_LABEL[OSK], stamp),
         "",
         "Read this instead of searching the disk. Generated by %s %s; re-run it to refresh." % (TOOL, VERSION),
         "Roles: B program, S sessions, P scratchpad/working files, D database, C config, K secret (never open), L logs, X cache, M models, E extension, W browser.",
         "Paths are user-agnostic (%s). Full listings: <id>_paths.txt. Places on other systems: KNOWN_LOCATIONS_ALL_OS.md." %
         ("%APPDATA%, %LOCALAPPDATA%, %USERPROFILE%" if OSK == "w" else "~"),
         ""]
    order = {"PRESENT": 0, "LEFTOVER": 1, "NOT FOUND": 2}
    for pid in sorted([i for i in PROV if selected(i)], key=lambda i: (order[status_of(i)], i)):
        st = status_of(pid)
        if st == "NOT FOUND":
            continue
        L.append("## %s - %s (%s)" % (pid, PROV[pid]["name"], st))
        if PROV[pid]["note"]:
            L.append("note: " + PROV[pid]["note"])
        by_role = {}
        for path, info in R.found[pid].items():
            by_role.setdefault(info["role"], []).append(portable(path))
        for role in "SPDCKLXMEBW?":
            if role in by_role:
                items = sorted(set(by_role[role]))
                shown = items[:12]
                L.append("- %s %s: %s%s" % (role, ROLE_NAMES[role], "; ".join(shown), (" (+%d more)" % (len(items) - 12)) if len(items) > 12 else ""))
        if R.registry[pid]:
            L.append("- R registry: " + "; ".join(sorted(set(r["where"] for r in R.registry[pid]))[:8]))
        L.append("")
    nf = [i for i in PROV if selected(i) and status_of(i) == "NOT FOUND"]
    L.append("## Not on this computer")
    L.append(", ".join(sorted(nf)))
    with open(os.path.join(out_dir, "AI_PATHS_FOR_MODELS.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


def write_scratchpads(out_dir, stamp):
    L = ["AI SCRATCHPADS AND WORKING FILES ON THIS %s COMPUTER - %s" % (OS_LABEL[OSK].upper(), stamp), "",
         "What agents generate while they work: scratch folders, plans, todos, checkpoints, snapshots,",
         "attachments, pasted text, tool output, artifacts and temporary scripts. They grow fast.",
         "Sizes marked >= stopped counting early on very big folders. Nothing was opened or changed.", ""]
    grand = 0
    for pid in sorted(PROV):
        rows = [(pth, i) for pth, i in R.found[pid].items() if i.get("role") == "P"]
        if not rows:
            continue
        tops = []
        for pth, i in sorted(rows, key=lambda r: len(r[0])):
            if not any(_under(pth, t) for t, _ in tops):
                tops.append((pth, i))
        tot = sum(i.get("bytes") or 0 for _, i in tops)
        grand += tot
        L.append("=== %s - %s   (%d places, %s)" % (pid, PROV[pid]["name"], len(rows), human(tot)))
        for pth, i in sorted(rows, key=lambda r: -(r[1].get("bytes") or 0)):
            meta = ""
            if i.get("measured"):
                meta = "%s%s, %d files, changed %s" % ("" if i.get("complete", True) else ">= ", human(i.get("bytes") or 0),
                                                       i.get("files") or 0, day(i.get("newest") or 0))
            L.append("  [P] %-90s %s" % (portable(pth), meta))
        L.append("")
    if R.project_scratch_info:
        L.append("=== inside project folders (%d)" % len(R.project_scratch_info))
        for pid, pth, m in sorted(R.project_scratch_info, key=lambda r: -((r[2] or {}).get("bytes") or 0)):
            meta = "%s, %d files, changed %s" % (human(m["bytes"]), m["files"], day(m["newest"])) if m else ""
            grand += (m or {}).get("bytes") or 0
            L.append("  [P] %-18s %-80s %s" % (pid, portable(pth), meta))
        L.append("")
    L[5:5] = ["TOTAL: about %s of scratch and working files." % human(grand), ""]
    with open(os.path.join(out_dir, "SCRATCHPADS.txt"), "w", encoding="utf-8-sig") as fh:
        fh.write("\n".join(L) + "\n")


def write_databases(out_dir, stamp):
    L = ["AI DATABASES AND TRANSCRIPTS ON THIS %s COMPUTER - %s" % (OS_LABEL[OSK].upper(), stamp), "",
         "Where the agents keep most of their data: SQLite databases (+ -wal/-shm/-journal), state.vscdb,",
         "LevelDB/IndexedDB folders, protobuf (.pb) conversations and JSONL transcripts.",
         "Biggest first. Nothing was opened or changed. 'leveldb' = a folder of LevelDB files, size summed.", ""]
    grand, rows_all = 0, []
    for pid in sorted(PROV):
        st = R.stores[pid]
        if not st:
            continue
        tot = sum(v[0] for v in st.values())
        rows_all.append((tot, pid))
    for tot, pid in sorted(rows_all, reverse=True):
        st = R.stores[pid]
        grand += tot
        kinds = {}
        for pth, (b, _m, k) in st.items():
            ext = "leveldb" if k == "leveldb" else (os.path.splitext(pth)[1].lower() or pth.rsplit("-", 1)[-1])
            kinds[ext] = kinds.get(ext, 0) + 1
        L.append("=== %s - %s   (%d stores, %s)   %s" % (pid, PROV[pid]["name"], len(st), human(tot),
                                                        ", ".join("%d %s" % (n, k) for k, n in sorted(kinds.items(), key=lambda x: -x[1]))))
        ordered = sorted(st.items(), key=lambda r: -r[1][0])
        for pth, (b, mt, k) in ordered[:60]:
            L.append("  [D] %10s  %s  %s%s" % (human(b), day(mt), portable(pth), "  (leveldb folder)" if k == "leveldb" else ""))
        if len(ordered) > 60:
            rest = sum(v[0] for _, v in ordered[60:])
            L.append("  ... and %d smaller ones, %s together (all of them are in ai_providers_map.json)" % (len(ordered) - 60, human(rest)))
        L.append("")
    L[5:5] = ["TOTAL: about %s in databases and transcripts." % human(grand), ""]
    with open(os.path.join(out_dir, "DATABASES.txt"), "w", encoding="utf-8-sig") as fh:
        fh.write("\n".join(L) + "\n")


def write_known_all(path):
    L = ["# Known AI provider locations on Windows, Linux and macOS", "",
         "From the %s catalog (ai_providers_catalog.py). Same on every computer; no scan needed." % TOOL,
         "Roles: B program, S sessions, D database, C config, K secret, L logs, X cache, M models, E extension.", ""]
    for p in CAT.PROVIDERS:
        L.append("## %s - %s%s" % (p["id"], p["name"], "  (speculative)" if p["speculative"] else ""))
        if p["note"]:
            L.append(p["note"])
        L.extend(known_locations(p)[1:])
        L.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


# ---------------------------------------------------------------- merge maps from several computers
def merge(files, out_dir):
    maps = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            maps.append(json.load(fh))
    unified = {"tool": TOOL, "version": VERSION, "merged": [m["os"] + " " + m["scanned"] for m in maps], "providers": {}}
    for m in maps:
        for p in m["providers"]:
            u = unified["providers"].setdefault(p["id"], {"name": p["name"], "kind": p["kind"], "status": {}, "found": {}})
            u["status"][m["os"]] = p["status"]
            u["found"][m["os"]] = sorted(set((f["role"], f["portable"]) for f in p["found"]))
    with open(os.path.join(out_dir, "UNIFIED_MAP.json"), "w", encoding="utf-8") as fh:
        json.dump(unified, fh, indent=1, default=list)
    L = ["# Unified AI provider map", "", "Merged: " + ", ".join(unified["merged"]), ""]
    for pid in sorted(unified["providers"]):
        u = unified["providers"][pid]
        L.append("## %s - %s" % (pid, u["name"]))
        L.append("status: " + ", ".join("%s %s" % (k, v) for k, v in sorted(u["status"].items())))
        for osn, rows in sorted(u["found"].items()):
            for role, pth in rows[:30]:
                L.append("- %s [%s] %s" % (osn, role, pth))
        L.append("")
    with open(os.path.join(out_dir, "UNIFIED_MAP.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    say("Unified map written: " + os.path.join(out_dir, "UNIFIED_MAP.md"))


# ---------------------------------------------------------------- main
ONLY = None


def open_folder(path):
    try:
        if OSK == "w":
            os.startfile(path)  # type: ignore[attr-defined]
        elif OSK == "m":
            fkproc.Popen(["open", path])
        elif shutil.which("xdg-open"):
            fkproc.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


# ---------------------------------------------------------------- elevation (admin / root)
# Windows hides Prefetch, parts of HKLM, services and other users' traces from normal
# programs. The scan therefore asks for admin rights ONCE (the UAC prompt) and keeps
# mapping the person who clicked: their profile folder and their registry hive (by SID),
# even when a different admin account approves the prompt.
USER_SID = None


def is_admin():
    if OSK == "w":
        try:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def current_sid():
    try:
        out = fkproc.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=20, moving=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        m = re.search(r"(S-1-[0-9-]+)", out)
        return m.group(1) if m else None
    except Exception:
        return None


def out_root():
    """Where maps and previews are written: one folder of the person's own, never the installed package."""
    root = os.path.join(HOME, ".fieldkit", "aiclean")
    os.makedirs(root, exist_ok=True)
    return root


def user_args():
    """Who the scan is for: passed to the elevated copy so it maps the right person."""
    args = ["--user-home", HOME]
    if OSK == "w":
        for flag, env in (("--user-appdata", "APPDATA"), ("--user-localappdata", "LOCALAPPDATA"), ("--user-temp", "TEMP")):
            if os.environ.get(env):
                args += [flag, os.environ[env]]
        sid = current_sid()
        if sid:
            args += ["--user-sid", sid]
    else:
        args += ["--owner", "%d:%d" % (os.getuid(), os.getgid())]
        for env in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
            if os.environ.get(env):
                args += ["--user-env", "%s=%s" % (env, os.environ[env])]
    return args


def may_ask_admin():
    """Asking for administrator rights is a person's choice at a real terminal: never a model's, a gate's or a test's."""
    if any(os.environ.get(k) for k in ("CI", "PYTEST_CURRENT_TEST", "FIELDKIT_SWEEP_MARK")):
        return False
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except (ValueError, OSError):
        return False


def try_elevate(argv, module="fieldkit.aiclean.mapper"):
    """Start an elevated copy. Returns True if it took over (this copy should just exit)."""
    if not may_ask_admin():
        return False
    launch = ["-m", module]
    rest = list(argv) + user_args() + ["--elevated"]
    if OSK == "w":
        try:
            import ctypes
            params = subprocess.list2cmdline(launch + rest + ["--pause"])
            say("  Asking Windows for admin rights (UAC) so every place can be read ...")
            # Windows Terminal, where there is one: it shows colors and emoji; the old console window draws boxes
            wt = shutil.which("wt")
            rc = 0
            if wt and not os.environ.get("AI_CLEANER_NO_WT"):
                rc = ctypes.windll.shell32.ShellExecuteW(
                    None, "runas", wt, subprocess.list2cmdline(["-d", HERE, sys.executable] + launch + rest + ["--pause"]),
                    HERE, 1)
            if rc <= 32:
                rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, HERE, 1)
            if rc > 32:
                say("  OK - the scan continues in the new window that just opened. You can close this one.")
                return True
        except Exception:
            pass
        say("  No admin rights (prompt declined). Scanning anyway; a few protected places will be skipped.")
        return False
    if shutil.which("sudo") and sys.stdin and sys.stdin.isatty():
        say("  Asking for admin rights (sudo password) so every place can be read. Press Ctrl+C to skip.")
        try:
            rc = fkproc.call(["sudo", sys.executable] + launch + rest)
            if rc == 0:
                return True
        except KeyboardInterrupt:
            pass
        say("  No admin rights. Scanning anyway; a few protected places will be skipped.")
    return False


def adopt_user(a):
    """Inside the elevated copy: point every path and HKCU at the person who clicked."""
    global HOME, TOK, PORTABLE, USER_SID
    if a.user_home:
        HOME = a.user_home
        os.environ["USERPROFILE" if OSK == "w" else "HOME"] = HOME
    for flag, env in ((a.user_appdata, "APPDATA"), (a.user_localappdata, "LOCALAPPDATA"), (a.user_temp, "TEMP")):
        if flag:
            os.environ[env] = flag
    for kv in a.user_env or []:
        k, _, v = kv.partition("=")
        if k:
            os.environ[k] = v
    if a.user_sid and a.user_sid != current_sid():
        USER_SID = a.user_sid
    TOK = real_tokens()
    if USER_SID and OSK == "w":
        TOK["DOCS"] = os.path.join(HOME, "Documents")
    PORTABLE = _portable_pairs()


def give_back(out_dir, owner):
    """Linux/macOS: files written as root are handed back to the person who ran the scan."""
    if not owner or OSK == "w" or not is_admin():
        return
    try:
        uid, gid = (int(x) for x in owner.split(":"))
        for root, dirs, files in os.walk(out_dir):
            for n in [root] + [os.path.join(root, f) for f in files]:
                os.chown(n, uid, gid)
    except Exception:
        pass


def main(argv=None):
    global ONLY
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(prog=TOOL, description="Map where AI agents, apps, models and runners keep their files.")
    ap.add_argument("--out")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--only")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--merge", nargs="+")
    ap.add_argument("--elevate", action="store_true", help="ask for admin rights (off unless a person types this at a terminal)")
    ap.add_argument("--no-elevate", action="store_true", help="accepted, does nothing (asking is off by default)")
    ap.add_argument("--pause", action="store_true", help="wait for Enter at the end (used by the elevated window)")
    for hidden in ("--user-home", "--user-appdata", "--user-localappdata", "--user-temp", "--user-sid", "--owner"):
        ap.add_argument(hidden, help=argparse.SUPPRESS)
    ap.add_argument("--user-env", action="append", help=argparse.SUPPRESS)
    ap.add_argument("--elevated", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.elevate and not (a.list or a.merge or a.elevated or is_admin()):
        if try_elevate(argv):
            return 10
    adopt_user(a)
    try:
        return _run(a)
    finally:
        if a.pause:
            try:
                from fieldkit.capture import profiles      # the one way Fieldkit holds an elevated window open
                profiles.wait_to_close_console()
            except Exception:
                pass


def _run(a):
    global ONLY
    if a.list:
        for p in CAT.PROVIDERS:
            say("%-22s %-7s %s" % (p["id"], p["kind"], p["name"]))
        return 0
    if a.merge:
        out = a.out or out_root()
        os.makedirs(out, exist_ok=True)
        merge(a.merge, out)
        return 0
    if a.only:
        ONLY = set(x.strip() for x in a.only.split(",") if x.strip())
        bad = ONLY - set(PROV)
        if bad:
            say("Unknown id(s): %s. See --list." % ", ".join(sorted(bad)))
            return 2
    out_dir = a.out or os.path.join(out_root(), "map-" + OSNAME)
    os.makedirs(out_dir, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    t0 = time.time()
    steps = [("Checking the places each AI tool is known to use", step_catalog),
             ("Looking inside code editors for AI extensions", step_extensions),
             ("Sweeping program, settings and package folders by name", step_sweep),
             ("Looking for downloaded AI models", step_models),
             ("Looking for traces of AI websites in browsers", step_browsers),
             ("Reading the Windows registry (read-only)" if OSK == "w" else "Checking installed packages", step_registry if OSK == "w" else step_packages),
             ("Checking commands, environment variables, shell history", step_path_env_history)]
    if not a.quick:
        steps.append(("Looking for AI files inside your project folders (max 45 s)", step_projects))
    steps.append(("Measuring sizes and listing folders" if not a.quick else "Listing folders", lambda: step_measure(a.quick)))
    say("")
    say("  %s %s  -  %s  -  read-only, nothing is changed or sent" % (TOOL, VERSION, OS_LABEL[OSK]))
    say("  admin rights: %s   mapping user folder: %s" % ("yes" if is_admin() else "no (some places skipped)", HOME))
    say("")
    for n, (label, fn) in enumerate(steps, 1):
        say("  [%d/%d] %s ..." % (n, len(steps), label))
        try:
            fn()
        except Exception as ex:  # one failing step never stops the map
            say("        (skipped: %s)" % ex)
    say("  [*] Writing the map ...")
    for pid in PROV:
        if selected(pid):
            write_provider(pid, out_dir, stamp)
    elapsed = int(time.time() - t0)
    counts = write_index(out_dir, stamp, elapsed)
    with open(os.path.join(out_dir, "ai_providers_map.json"), "w", encoding="utf-8") as fh:
        json.dump(to_json(stamp), fh, indent=1)
    write_for_models(out_dir, stamp)
    write_scratchpads(out_dir, stamp)
    write_databases(out_dir, stamp)
    write_known_all(os.path.join(out_dir, "KNOWN_LOCATIONS_ALL_OS.md"))
    say("")
    say("  " + "=" * 64)
    say("   DONE in %d seconds." % elapsed)
    say("   %d AI tools installed, %d with leftovers, %d not here." % (counts["PRESENT"], counts["LEFTOVER"], counts["NOT FOUND"]))
    say("   Your map:  %s" % out_dir)
    say("   Start with INDEX.txt")
    say("  " + "=" * 64)
    give_back(out_dir, a.owner)
    if not a.no_open:
        open_folder(out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
