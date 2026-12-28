#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI.providers.Cleaner  -  stage 2 of AI.providers.Mapping.Discovery
==================================================================

Frees disk space that AI coding agents, AI editors, chat apps and model runners
leave behind: caches, logs, crash dumps, scratchpads, old conversations,
databases, and everything left over from AI tools that were uninstalled.

ONE CLICK: double-click START-Cleaner-Windows.bat (or START-Cleaner-Linux.sh /
START-Cleaner-macOS.command), click Yes on the admin prompt, pick a number.

SAFE BY DESIGN
  * It first SHOWS what it would remove and how much space that frees.
    Nothing moves until you type YES.
  * Everything goes to the Recycle Bin / Trash. Nothing is deleted for good:
    you can restore any item from there. Space is really freed when you empty it.
  * Never touched: anything inside a git project, your Documents, Desktop and
    Downloads folders, programs and settings of AI tools you still have
    installed, their passwords/tokens, and downloaded models (unless you pick
    the models option on purpose).
  * A tool that is running right now is mapped and measured too; only what it touched
    within --busy-age (default 1 day) stays where it is, and the screen lists it.
  * Every run writes a log listing each moved item and where it went.
  * Registry keys (only for tools that are already uninstalled) are saved to a
    .reg backup file before removal; double-click the backup to put them back.

The menu (in the computer's language: en ro es it fr de pt, or --lang):
  1  Quick tidy        only caches and logs                       (--do tidy)
  2  Clean slate       chats, tool output, scratch scripts, temp files and caches of
                       EVERY AI tool, before recording new lessons; scripts are zipped
                       first; programs, settings, logins, skills, memory stay (--do slate)
  3  Leftovers         what uninstalled AI tools left              (--do leftovers)
  4  Uninstall AI      level 6 below                               (--do uninstall)
  5  Unused packages   level 7 below                               (--do packages)
  6  Downloaded models only model files                            (--do models)
  7  Step by step      the levels below

Levels (each includes the ones above it):
  1  Safe clean       caches, logs, crash dumps, temporary agent files
  2  + scratchpads    plans, todos, checkpoints, artifacts, tool output
  3  + conversations  chat history, transcripts and databases (SQLite, LevelDB ...)
  4  + leftovers      EVERYTHING left by AI tools that are no longer installed
  5  + models         downloaded model weights (can be tens of GB)
  6  Remove AI tools   you pick the tools you do not want any more: each is uninstalled
                     and EVERY trace goes (program, settings, logins, chats, models ...)
  7  Package leftovers unused packages, old snap versions, flatpak/snap data of removed
                     apps, unused runtimes, dead AppImage entries, npm/pip/uv caches

  8  Clean slate       the same as menu choice 2

Command line:  python AI.providers.Cleaner.py [--do NAME | --level N] [--only id,id] [--yes]
               [--preview] [--older-than 30m|24h|7d|4w] [--lang ro] [--elevate]
"""

import argparse
import datetime as _dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
from fieldkit import asking, proc as fkproc
from fieldkit.aiclean import mapper as D, remove as RM, recipes as RC, text as TX, screen as SC
from fieldkit.aiclean import after as AF, forensic as FX, pick as PK, capture as CAP
D.TX = TX      # the recipe checker prints its progress in the same language
D.SC = SC      # the recipe checker moves the live line too
say = SC.say
c = SC.c
TOOL = "AI.providers.Cleaner"

LEVELS = {
    1: ("Safe clean", "caches, logs, crash dumps, temporary agent files"),
    2: ("+ scratchpads", "plans, todos, checkpoints, artifacts, tool output"),
    3: ("+ conversations", "chat history, transcripts and databases"),
    4: ("+ leftovers", "everything left by AI tools that are no longer installed"),
    5: ("+ models", "downloaded model weights"),
}
EXTRA = {
    6: ("Remove AI tools", "you pick tools you do not want: uninstalled + every trace"),
    7: ("Package leftovers", "unused packages, old snaps, flatpak runtimes, dev caches"),
    8: ("Clean slate", "fresh start before recording lessons: chats, tool output, scratch, temp scripts, caches"),
}
# --do names (easy to remember) -> internal choice. 9 = leftovers only, 10 = models only.
DO = {"tidy": 1, "slate": 8, "clean-slate": 8, "fresh": 8, "leftovers": 9, "uninstall": 6, "remove": 6,
      "packages": 7, "models": 10, "audit": 11, "check": 11, "capture": 12, "before-capture": 12}
# Which roles each level removes, for tools that are still installed (PRESENT).
ROLES_PRESENT = {1: set("XL"), 2: set("XLP"), 3: set("XLPSDW"), 4: set("XLPSDW"), 5: set("XLPSDWM")}


# ---------------------------------------------------------------- safety
def protected_roots():
    t = D.TOK
    roots = [t.get("DOCS"), t.get("DL"), os.path.join(D.HOME, "Desktop"), os.path.join(D.HOME, "OneDrive"), HERE]
    for tpl in D.CAT.PROJECT_ROOTS:
        hits, _ = D.expand(tpl)
        roots.extend(hits)
    return [r for r in roots if r]


def in_git(path):
    """True if PATH is inside a git work tree (checked up to, not including, the home folder)."""
    home = os.path.normcase(os.path.normpath(D.HOME))
    cur = os.path.normpath(path if os.path.isdir(path) else os.path.dirname(path))
    while True:
        if os.path.normcase(cur) == home:
            return False
        if os.path.exists(os.path.join(cur, ".git")):
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent


# Process name -> folder name of that browser's profile root: an open browser's storage is left alone.
BROWSERS = {"chrome": "google/chrome", "google-chrome": "google-chrome", "chromium": "chromium", "firefox": "mozilla",
            "firefox-esr": "mozilla", "gorilla-unleashed": "mozilla", "librewolf": "librewolf", "brave": "brave-browser",
            "msedge": "edge", "vivaldi": "vivaldi", "vivaldi-bin": "vivaldi", "opera": "opera"}
INTERPRETERS = ("node", "bun", "deno", "python", "python3")


def _process_names():
    """(names, scripts): program names, plus the script names run by node/python (exact matches only)."""
    if D.OSK == "w" and sys.platform == "win32":
        out = fkproc.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=30, moving=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return [l.split('","')[0].strip('"') for l in out.splitlines() if l], []
    if D.OSK == "l":
        cmds = []
        for d in os.listdir("/proc"):
            if d.isdigit():
                try:
                    with open("/proc/%s/cmdline" % d, "rb") as fh:
                        cmds.append(fh.read().decode("utf-8", "replace").split("\0"))
                except OSError:
                    pass                          # the process ended
    else:                                         # "comm" is cut short by ps, so read the arguments
        out = fkproc.run(["ps", "-axo", "args="], capture_output=True, text=True, timeout=30, moving=True).stdout
        cmds = [l.split() for l in out.splitlines()]
    names, scripts = [], []
    for c in cmds:
        if not c or not c[0]:
            continue
        base = os.path.basename(c[0].split(" ")[0])
        names.append(base)
        if base in INTERPRETERS:
            args = [x for x in c[1:] if x and not x.startswith("-")]
            if args:
                scripts.append(os.path.basename(args[0]))
    return names, scripts


def running_browser_roots():
    try:
        names = _process_names()[0]
    except Exception:
        return []
    keys = {BROWSERS[k] for k in (re.sub(r"\.exe$", "", n, flags=re.I).lower() for n in names) if k in BROWSERS}
    roots = []
    for _osm, tpl in list(D.CAT.CHROMIUM_ROOTS) + list(D.CAT.FIREFOX_ROOTS):
        if any(k in tpl.lower().replace("{xcfg}", "").replace("{home}", "") for k in keys):
            roots.extend(D.expand(tpl)[0])
    return roots


def running_providers():
    """Ids of AI tools with a process running right now."""
    try:
        names, scripts = _process_names()
    except Exception:
        return set(), False
    ids = set()
    for n in names:
        base = re.sub(r"\.exe$", "", n, flags=re.I)
        for pid in D.match_name(base):
            ids.add(pid)
        for p in D.CAT.PROVIDERS:
            if base.lower() in [e.lower() for e in p["exe"]]:
                ids.add(p["id"])
    for n in scripts:
        for p in D.CAT.PROVIDERS:
            if re.sub(r"\.[cm]?js$|\.py$", "", n).lower() in [e.lower() for e in p["exe"]]:
                ids.add(p["id"])
    return ids, True


def whole_store(path):
    """A browser/LevelDB database is one unit: taking single files out of it corrupts it."""
    parts = path.split(os.sep)
    for n, part in enumerate(parts):
        if part.lower().endswith(".leveldb"):
            return os.sep.join(parts[:n + 1])
    return path


def windows_owned(path):
    """A Windows app package (WindowsApps) or Windows itself: Windows owns these files. Taking them over
    would break the app for every account; the app is removed with its uninstaller (option 4) instead."""
    if D.OSK != "w":
        return False
    low = os.path.normcase(os.path.abspath(path))
    sysroot = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    if os.sep + "windowsapps" + os.sep in low + os.sep and not low.startswith(os.path.normcase(D.HOME) + os.sep):
        return True
    return low == sysroot or low.startswith(sysroot + os.sep)


_PIP = {}


def _site_folders(env):
    """Where an environment keeps its packages: Windows lib/site-packages, Linux/macOS lib/pythonX.Y/site-packages."""
    sites = [os.path.join(env, "lib", "site-packages"), os.path.join(env, "Lib", "site-packages")]
    for e in D.safe_scandir(os.path.join(env, "lib")):
        if e.name.startswith("python"):
            sites.append(os.path.join(e.path, "site-packages"))
    return sites


def _record_launchers(dist_info, own):
    try:
        with open(os.path.join(dist_info.path, "RECORD"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                rel = line.split(",", 1)[0].replace("\\", "/").lower()
                if rel.startswith(("../../scripts/", "../../../bin/", "../../bin/")):
                    own[rel.rsplit("/", 1)[-1]] = dist_info.name[:-len(".dist-info")].rsplit("-", 1)[0]
    except OSError:
        pass


def pip_owner(path):
    """The Python package whose launcher this is (pip writes hf.exe, chroma.exe ... into Python's Scripts folder
    and lists them in the package's RECORD). Moving one breaks that package; pip removes packages."""
    d, name = os.path.split(os.path.normcase(os.path.abspath(path)))
    if os.path.basename(d) not in ("scripts", "bin"):
        return None
    if d not in _PIP:
        own = {}
        for site in _site_folders(os.path.dirname(d)):
            for e in D.safe_scandir(site):
                if e.name.endswith(".dist-info"):
                    _record_launchers(e, own)
        _PIP[d] = own
    return _PIP[d].get(name)


def outside_user(path):
    """Linux/macOS: only the home and temp folders are cleaned, never /etc, /usr, /opt ...
    Windows: never Windows app packages or Windows itself (see windows_owned)."""
    if D.OSK == "w":
        return windows_owned(path)
    return not any(D._under(path, r) for r in (D.HOME, D.TOK.get("TEMP")))


MODEL_FILES = (".gguf", ".safetensors", ".ggml", ".llamafile")


def holds(path, models):
    """Why a folder must not be taken whole: a git project or (unless wanted) model files inside it."""
    if not os.path.isdir(RC.ext(path)) or os.path.islink(RC.ext(path)):
        return "model file" if models and path.lower().endswith(MODEL_FILES) else None
    stack = [path]
    while stack:
        d = stack.pop()
        entries, _err = RC._scandir(d)
        for e in entries:
            low = e.name.lower()
            if low == ".git":
                return "git project inside"
            try:
                isdir = e.is_dir(follow_symlinks=False) and not e.is_symlink() and not (
                    hasattr(e, "is_junction") and e.is_junction())      # never walk through a link or junction
            except OSError:
                continue
            if isdir:
                stack.append(e.path)
            elif models and low.endswith(MODEL_FILES):
                return "model files inside (level 5 only)"
    return None


# ---------------------------------------------------------------- what to remove
STARTED = time.time()
_PROBES = {}


def probe(path, models, busy):
    """Everything plan() must know about one place, found by walking it: inside git, what it holds, its size,
    and (for a running tool) whether it was touched lately. Remembered for the whole run: the menu and the
    chosen option ask about the same places, and the disk is read only once."""
    key = (D.norm(path), models, busy)
    if key in _PROBES:
        return _PROBES[key]
    SC.STATUS.tick(where=path)
    git = in_git(path)
    held = None if git else holds(path, models)
    bwhy = bsize = None
    if busy and not git and not held:
        bwhy, bsize, _f, _n = RC.inspect(path, None, STARTED - RC.BUSY_AGE)
    size = _size(path) if not (git or held) else 0
    _PROBES[key] = out = (git, held, size, bwhy, bsize)
    return out


def installed_names():
    """Plain names of every installed program (Windows uninstall list, Start menu, program folders, running
    programs), lower case, letters and digits only. Used to tell a desktop app that is gone from one that is not."""
    names = set()

    def add(x):
        x = re.sub(r"[^a-z0-9]", "", (x or "").lower())
        if len(x) >= 3:
            names.add(x)
    if D.OSK == "w":
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for sub in (r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                        r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
                try:
                    k = winreg.OpenKey(root, sub)
                except OSError:
                    continue
                with k:
                    i = 0
                    while True:
                        try:
                            name = winreg.EnumKey(k, i)
                        except OSError:
                            break
                        i += 1
                        add(name)
                        try:
                            with winreg.OpenKey(k, name) as kk:
                                add(winreg.QueryValueEx(kk, "DisplayName")[0])
                        except OSError:
                            pass
        menus = [os.path.join(D.TOK.get("APPDATA") or "", r"Microsoft\Windows\Start Menu"),
                 os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu")]
        dirs = [os.path.join(D.TOK.get("LOCAL") or "", "Programs"), os.environ.get("ProgramFiles"),
                os.environ.get("ProgramFiles(x86)")]
    else:
        menus = [os.path.join(D.TOK.get("XDATA") or "", "applications"), "/usr/share/applications"]
        dirs = ["/Applications", os.path.join(D.HOME, "Applications"), "/opt"]
    for m in menus:
        for root, _d, files in os.walk(m):
            for f in files:
                add(os.path.splitext(f)[0])
    for d in dirs:
        for e in D.safe_scandir(d or ""):
            add(os.path.splitext(e.name)[0])
    try:
        procs, _scripts = _process_names()
        for n in procs:
            add(re.sub(r"(?i)\.exe$", "", n))
    except Exception:
        pass
    return names


VERSIONED = re.compile(r"^(.*?)[-_ ]v?(\d+(?:\.\d+)+)([-_.][0-9a-z.-]*)?$", re.I)


def _vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", v))


def mark_orphans(data):
    """Traces left inside a tool family that is still installed, which 'leftovers' must also offer:
    - an updater folder: it only holds downloaded installers (the app downloads them again when it needs one);
    - older versions next to the newest one (copilot-desktop-gh-2.96.0 beside 2.103.3): the newest stays;
    - the data of a desktop app that is gone while its command-line sibling stays (Qwen Code Desktop)."""
    names = None
    for p in data["providers"]:
        if p["status"] != "PRESENT":
            continue
        groups = {}
        for f in p["found"]:
            path = f["path"]
            base = os.path.basename(path.rstrip("\\/"))
            low = os.path.normcase(path)
            if windows_owned(path) or (os.sep + "packages" + os.sep) in low:
                continue                                  # Windows app packages: never by name
            if re.search(r"(?i)[-_. ]updater$", base) and f["role"] in "BX?":
                f.update(role="X", orphan="downloaded update installers: the app downloads them again when needed",
                         what="downloaded update installers")
                continue
            m = VERSIONED.match(base)
            if m and os.path.isdir(path):
                groups.setdefault((os.path.dirname(path).lower(), m.group(1).lower()), []).append((_vkey(m.group(2)), f))
            if "desktop" in base.lower() and f["role"] in "SCX?" and \
                    os.path.dirname(path).lower() in (os.path.normcase(D.TOK.get("APPDATA") or "?").lower(),
                                                      os.path.normcase(D.TOK.get("LOCAL") or "?").lower(),
                                                      os.path.normcase(D.TOK.get("XCFG") or "?").lower()):
                if names is None:
                    names = installed_names()
                app = re.sub(r"[^a-z0-9]", "", re.split(r"(?i)[-_ .]?desktop", base)[0].lower())
                if app and len(app) >= 3 and not any(app in n for n in names):
                    f["orphan"] = "the desktop app is no longer installed; only its data is left"
        for (_parent, _stem), rows in groups.items():
            if len(rows) < 2:
                continue
            rows.sort(key=lambda r: r[0])
            for _v, f in rows[:-1]:
                f.update(role="X", orphan="an older version: the newest one (%s) stays" %
                         os.path.basename(rows[-1][1]["path"]), what="older version")


def orphan_ids(data):
    return {p["id"] for p in data["providers"] if p["status"] == "PRESENT" and any(f.get("orphan") for f in p["found"])}


def plan(data, level, only, older_days, protected, running, browser_roots=(), leftovers=False):
    """leftovers=True (choice 3): uninstalled tools whole, and of installed tools only the traces mark_orphans
    found (updater downloads, older versions, data of a desktop app that is gone)."""
    cutoff = time.time() - older_days * 86400 if older_days else None
    items, skipped, taken = [], [], set()
    owners = Owners((f["path"], p["id"], p["status"]) for p in data["providers"] for f in p["found"])
    protected_t = D.Tree(protected)
    work = []
    for p in data["providers"]:
        pid, status = p["id"], p["status"]
        if only and pid not in only:
            continue
        if status == "NOT FOUND":
            continue
        allowed = set(ROLES_PRESENT[level])
        if level >= 4 and status == "LEFTOVER":
            allowed |= set("BCEKSDPXLW?")       # the tool is gone: all of its traces may go
        rows = sorted(p["found"], key=lambda f: len(f["path"]))
        if leftovers and status == "PRESENT":
            rows = [f for f in rows if f.get("orphan")]
            allowed = set("BCSDPXLW?")          # only what mark_orphans proved is left over
            if not rows:
                continue
        elif status == "PRESENT":
            rows = _split_roots(rows, allowed)
        rows = _split_foreign(rows, pid, owners, skipped=skipped)
        work.append((p, allowed, rows))
    # walk every candidate place at once, many in parallel; the loop below then only reads the answers
    wanted = []
    for p, allowed, rows in work:
        for f in rows:
            path, role = f["path"], f["role"]
            if whole_store(path) != path or path.lower().endswith(".leveldb"):
                path, role = whole_store(path), "W"
            if role in allowed and not protected_t.covers(path):
                wanted.append((path, level < 5, p["id"] in running))
    SC.STATUS.tick(done=0, total=len(wanted))
    with RC.ThreadPoolExecutor(RC.WORKERS) as pool:
        list(pool.map(lambda w: probe(*w), wanted))
    for p, allowed, rows in work:
        pid, status = p["id"], p["status"]
        chosen_t = D.Tree()
        busy = pid in running                     # listed and measured; only what it touched lately stays
        chosen = []
        for f in rows:
            path, role = f["path"], f["role"]
            if f.get("source") == "sweep" and os.path.isfile(path) and \
                    os.path.normcase(os.path.dirname(path)) == os.path.normcase(D.HOME):
                skipped.append((pid, "a loose file in your home folder, found by its name only - check by hand: " + path))
                continue
            if whole_store(path) != path or path.lower().endswith(".leveldb"):
                path, role = whole_store(path), "W"
            portable = path                  # real path on screen, preview and log: it can be pasted anywhere
            if role not in allowed:
                continue
            if f["source"] in ("path",) and status == "PRESENT":
                continue
            if chosen_t.covers(path):
                continue                          # already covered by a parent folder
            if protected_t.covers(path):
                skipped.append((pid, "protected folder (Documents/Desktop/Downloads/projects): " + portable))
                continue
            if windows_owned(path):
                skipped.append((pid, "windows app package: " + portable))
                continue
            if pip_owner(path):
                skipped.append((pid, "launcher of the python package %s (pip): %s" % (pip_owner(path), portable)))
                continue
            if outside_user(path):
                skipped.append((pid, "system location, outside your home folder: " + portable))
                continue
            if any(D._under(path, r) for r in browser_roots):
                skipped.append((pid, "its browser is open - close it and run again: " + portable))
                continue
            if f["source"] == "sweep" and status == "LEFTOVER" and os.path.isdir(path) and any(
                    D.role_of(e.name) == "K" for e in D.safe_scandir(path)):
                skipped.append((pid, "found by name only and holds a secret file, check by hand: " + portable))
                continue
            if not os.path.lexists(RC.ext(path)):
                continue
            git, held, size, bwhy, bsize = probe(path, level < 5, busy)
            if git:
                skipped.append((pid, "inside a git project: " + portable))
                continue
            if cutoff and RC.lstat(path).st_mtime > cutoff:
                continue
            if busy and bwhy and "changed recently" in bwhy:
                RC.note_inuse(pid, path, portable, bsize)
                skipped.append((pid, "in use now by the running tool: " + portable))
                continue
            if held:
                skipped.append((pid, held + ": " + portable))
                continue
            chosen.append(path)
            chosen_t.add(path)
            if os.path.normcase(path) in taken:
                continue                          # two tools claim the same place: it is listed (and moved) once
            taken.add(os.path.normcase(path))
            items.append({"pid": pid, "path": path, "portable": portable, "role": role,
                          "bytes": (f.get("bytes") if path == f["path"] else 0) or size, "status": status, "what": f.get("orphan")})
    regs = []
    if level >= 4 and D.OSK == "w":
        for p in data["providers"]:
            if p["status"] != "LEFTOVER" or (only and p["id"] not in only):
                continue
            for r in p["registry"]:
                if r["kind"] in ("software-key", "class", "app-path", "uninstall-entry", "autostart-none"):
                    regs.append({"pid": p["id"], "key": r["where"], "kind": r["kind"]})
    return items, skipped, regs


KEEP_ROLES = set("CKEB")   # settings, secrets, extensions, program files of an installed tool


def _split_roots(rows, allowed):
    """For an installed tool, never take a whole folder that also holds its settings, logins,
    extensions or program files: take only the matching sub-folders inside it instead."""
    out = []
    prog = [f["path"] for f in rows if f["role"] == "B"]
    for f in rows:
        kids = f.get("children") or []
        roles = {D.role_of(k.rstrip("/")) for k in kids}
        if f["role"] == "B" or any(D._under(f["path"], b) for b in prog):
            continue                          # program folder of an installed tool: never touched
        if f.get("source") == "sweep" and f["role"] in "S?C":
            continue                          # found by name only (e.g. runtime bundles): not sure, leave it
        if f["role"] == "P" and D.TOK.get("TEMP") and \
                os.path.normcase(os.path.dirname(f["path"])) == os.path.normcase(D.TOK["TEMP"]):
            out.append(f)                     # scratch lying directly in TEMP: temporary as a whole
            continue
        unknown = "?" in roles and os.path.dirname(f["path"]) in (D.HOME, D.TOK.get("XCFG"), D.TOK.get("XDATA"))
        if os.path.isdir(f["path"]) and (unknown or roles & KEEP_ROLES or f["role"] in KEEP_ROLES):
            for k in kids:
                r = D.role_of(k.rstrip("/"))
                if r in allowed:
                    sub = os.path.join(f["path"], k.rstrip("/"))
                    out.append({"path": sub, "portable": sub, "role": r, "source": "inside " + f["portable"],
                                "bytes": None, "children": []})
            continue
        out.append(f)
    return sorted(out, key=lambda f: len(f["path"]))


_GENERIC = None


def generic_root(path):
    """Folders every program shares (home, AppData, Programs, ~/.config, the sweep roots ...): two tools
    sitting side by side there share nothing. Only a tool's own folder (like ~/.gemini) is shared."""
    global _GENERIC
    if _GENERIC is None:
        roots = [D.HOME] + [v for v in D.TOK.values() if isinstance(v, str)]
        for item in D.CAT.SWEEP_ROOTS:
            roots.extend(D.expand(item[1])[0])
        _GENERIC = {os.path.normcase(os.path.normpath(r)) for r in roots if r}
    return os.path.normcase(os.path.normpath(path)) in _GENERIC


class Owners:
    """Every mapped place and the tool it belongs to, indexed: 'whose places lie inside this folder?' is one lookup."""

    def __init__(self, rows):
        self.tree = D.Tree()
        self.by = {}
        for path, pid, status in rows:
            n = D.norm(path)
            self.tree.add(n)
            self.by.setdefault(n, []).append((n, pid, status))

    def under(self, path):
        return [x for n in self.tree.inside(path) for x in self.by[n]]


def _split_foreign(rows, pid, owners, depth=0, skipped=None, who=None):
    """Never take a folder that also holds ANOTHER tool's data (e.g. ~/.gemini holds Antigravity):
    go inside it and keep only the parts that do not belong to someone else."""
    out = []
    for f in rows:
        path = f["path"]
        owned = owners.under(path)
        foreign = [o for o, op, _st in owned if op != pid]
        shared_live = any(st == "PRESENT" for o, op, st in owned if op != pid)
        if not foreign:
            parent = os.path.dirname(path)
            sibling_live = not generic_root(parent) and any(
                st == "PRESENT" and op != pid for o, op, st in owners.under(parent))
            if sibling_live and f["role"] in KEEP_ROLES:
                if skipped is not None:      # e.g. ~/.gemini/GEMINI.md is also read by Antigravity
                    skipped.append((who or pid, "next to a tool you still use, may be shared, kept: " + path))
                continue
            out.append(f)
            continue
        if depth >= 3 or not os.path.isdir(path):
            continue
        subs = []
        foreign_set = set(foreign)
        for e in D.safe_scandir(path):
            if D.norm(e.path) in foreign_set:
                continue                      # that one belongs to another tool
            r = D.role_of(e.name)
            if shared_live and (r in KEEP_ROLES or r == "?"):
                continue                      # shared with a tool still in use: keep its settings
            subs.append({"path": e.path, "portable": e.path, "role": f["role"] if r == "?" else r,
                         "source": "inside " + f["portable"], "bytes": None, "children": []})
        out.extend(_split_foreign(subs, pid, owners, depth + 1, skipped, who))
    return sorted(out, key=lambda f: len(f["path"]))


def _size(path):
    m = D.measure(path, budget_s=3)
    return (m or {}).get("bytes") or 0


# ---------------------------------------------------------------- Recycle Bin / Trash
def to_trash(path):
    if D.OSK == "w":
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p),
                        ("pTo", ctypes.c_wchar_p), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_wchar_p)]
        FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI, FOF_WANTNUKEWARNING = 3, 4, 0x10, 0x40, 0x400, 0x4000
        op = SHFILEOPSTRUCTW(None, FO_DELETE, os.path.abspath(path) + "\0", None,
                             FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_WANTNUKEWARNING, False, None, None)
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if rc != 0 or op.fAnyOperationsAborted:
            raise TrashError(rc, "Windows refused (code %s)" % rc)
        if os.path.lexists(RC.ext(path)):
            raise TrashError(32, "still there after the move (something holds it open)")
        AF.note(os.path.abspath(path))
        return "Recycle Bin"
    if D.OSK == "m":
        dest_dir = os.path.join(D.HOME, ".Trash")
    else:
        if shutil.which("gio"):
            r = fkproc.run(["gio", "trash", path], capture_output=True, text=True)
            if r.returncode == 0:
                AF.note(os.path.abspath(path))
                return "Trash"
        dest_dir = os.path.join(D.TOK["XDATA"], "Trash", "files")
        info_dir = os.path.join(D.TOK["XDATA"], "Trash", "info")
        os.makedirs(info_dir, exist_ok=True)
    os.makedirs(dest_dir, exist_ok=True)
    base = os.path.basename(path.rstrip("/"))
    dest = os.path.join(dest_dir, base)
    n = 1
    while os.path.lexists(dest):
        n += 1
        dest = os.path.join(dest_dir, "%s.%d" % (base, n))
    info = None
    if D.OSK == "l":                       # the restore record first (the spec's order), removed again if the move fails
        info = os.path.join(info_dir, os.path.basename(dest) + ".trashinfo")
        with open(info, "w") as fh:
            fh.write("[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (urllib.parse.quote(os.path.abspath(path)),
                                                                 _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")))
    try:
        shutil.move(path, dest)
    except BaseException:
        if info and os.path.exists(info):
            os.remove(info)
        raise
    AF.note(os.path.abspath(path), dest=dest)
    AF.TRASHED[-1]["info"] = info
    return "Trash (" + dest + ")"


class TrashError(OSError):
    """The bin refused a place; .code is Windows' answer (32 = open in a program, 5/120 = access denied ...)."""

    def __init__(self, code, text):
        OSError.__init__(self, text)
        self.code = code


DENIED = (5, 0x78)
IN_USE = (32, 33)
TOO_LONG = (0x79, 0x7C, 0x81, 206)
GONE = (2, 3, 0x7C + 0x1000)


def _plain_size(path):
    try:
        st = RC.lstat(path)
    except OSError:
        return 0
    if os.path.isdir(RC.ext(path)) and not RC.is_link(st):
        return RC.inspect(path, None, None)[1]
    return st.st_size


def has_long(path, limit=250):
    """Any path at or inside PATH that the Recycle Bin would refuse for its length."""
    if len(path) >= limit:
        return True
    stack = [path]
    while stack:
        entries, _err = RC._scandir(stack.pop())
        for e in entries:
            p = RC.plain(e.path)
            if len(p) >= limit:
                return True
            try:
                if e.is_dir(follow_symlinks=False) and not e.is_symlink():
                    stack.append(e.path)
            except OSError:
                pass
    return False


def too_deep_for_bin(path):
    """Would any path inside be longer than 259 characters once it sits in the Recycle Bin? Explorer can then
    neither empty nor restore it (Windows accepts it, and the bin is stuck with it)."""
    rel = RC.DEEPEST.get(os.path.normcase(path))
    if rel is None:
        return has_long(path, len(os.path.dirname(path)) + 259 - RC.BIN_PREFIX)
    return rel + RC.BIN_PREFIX >= 259


def via_short(path, log):
    """Windows' Recycle Bin takes no path longer than 260 characters, but AI tools nest deeper than that.
    So the place is first renamed to a short spot on the SAME drive (instant, nothing is copied), folders that
    are still too deep are lifted up beside it, and then everything goes to the bin. If anything fails, every
    rename is undone in reverse order and the place is exactly where it was."""
    drive = os.path.splitdrive(os.path.abspath(path))[0]
    base = None
    for root in (drive + "\\~AIC", os.path.join(D.HOME, "~AIC")):
        try:
            os.makedirs(RC.ext(root), exist_ok=True)
            base = root
            break
        except OSError:
            continue
    if not base:
        return False
    moves, n = [], [0]

    def spot(name):
        while True:
            n[0] += 1
            d = os.path.join(base, str(n[0]))
            if not os.path.lexists(d):
                os.makedirs(d)
                return os.path.join(d, name)

    try:
        first = spot(os.path.basename(path))
        os.rename(RC.ext(path), RC.ext(first))
        moves.append((path, first))
        home_of = {first: path}                     # each short spot -> where its content really came from

        def original(now):
            for staged in sorted(home_of, key=len, reverse=True):
                if now == staged or now.startswith(staged + os.sep):
                    return home_of[staged] + now[len(staged):]
            return now

        lifted = []
        for _round in range(100000):               # lift folders until nothing inside is too deep for the bin
            found = None
            for staged in [m[1] for m in moves]:
                stack = [staged]
                while stack and found is None:
                    d = stack.pop()
                    for e in RC._scandir(d)[0]:
                        p = RC.plain(e.path)
                        try:
                            isdir = e.is_dir(follow_symlinks=False) and not e.is_symlink()
                        except OSError:
                            isdir = False
                        if len(p) - len(base) + RC.BIN_PREFIX >= 250:
                            found = p if isdir else d          # a long file name lifts the folder it is in
                            break
                        if isdir:
                            stack.append(p)
                if found is not None:
                    break
            if found is None or any(found == m[1] for m in moves):
                break                                  # done (or a single name is too long to ever fit)
            target = spot(os.path.basename(found))
            lifted.append((original(found), found, target))
            home_of[target] = original(found)
            os.rename(RC.ext(found), RC.ext(target))
            moves.append((found, target))
        true_place = {staged: orig for orig, _was, staged in lifted}
        true_place[first] = path
        for _orig, staged in reversed(moves):       # deepest first, so each parent is whole when it goes
            to_trash(staged)
            AF.fix_true(os.path.abspath(staged), true_place.get(staged, staged))
            log.append("MOVED   %s -> %s  (through the short path %s: restore it from there, then move it back)"
                       % (true_place.get(staged, staged), _bin(), staged))
        return True
    except OSError:
        for orig, staged in reversed(moves):
            try:
                if os.path.lexists(RC.ext(staged)):
                    os.rename(RC.ext(staged), RC.ext(orig))
            except OSError:
                log.append("CHECK   %s is at %s - move it back by hand" % (orig, staged))
        return False
    finally:
        for entry in sorted(RC._scandir(base)[0], key=lambda e: -len(e.path)):
            try:
                os.rmdir(entry.path)                # only the empty helper folders this run made
            except OSError:
                pass
        try:
            os.rmdir(base)
        except OSError:
            pass


def takeover(path, log):
    """Access denied on a place this cleaner already chose inside your own home: make it yours again with
    Windows' own takeown and icacls (what Fieldkit's Take Ownership does), then try once more. Only for places
    under your home folder; never system files, never another user's folders."""
    if D.OSK != "w" or not D.is_admin() or not D._under(path, D.HOME):
        return False
    sysdir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        who = fkproc.run([os.path.join(sysdir, "whoami.exe"), "/user", "/fo", "csv", "/nh"], capture_output=True,
                             text=True, timeout=10, moving=True, creationflags=flags).stdout
        sid = D.USER_SID or who.strip().split(",")[-1].strip('"')
        if not re.fullmatch(r"S-1-(?:\d+-)+\d+", sid or ""):
            return False
        fkproc.run([os.path.join(sysdir, "takeown.exe"), "/f", path, "/r", "/skipsl"], capture_output=True,
                       timeout=600, moving=True, creationflags=flags, stdin=subprocess.DEVNULL)
        r = fkproc.run([os.path.join(sysdir, "icacls.exe"), path, "/grant", "*%s:F" % sid, "/t", "/c", "/q"],
                           capture_output=True, timeout=600, moving=True, creationflags=flags, stdin=subprocess.DEVNULL)
        log.append("OWNED   %s  (takeown + icacls: it belongs to you again)" % path)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def move_item(pid, path, size, left, log, depth=0):
    """Move one place to the bin -> bytes moved. When the bin refuses the whole place, take what it can:
    access denied -> take ownership and retry; too long -> through a short path; open files -> piece by piece,
    so a running app keeps only the files it really has open. Every piece that stays is listed with why."""
    if D.OSK == "w" and too_deep_for_bin(path) and via_short(path, log):
        return size              # deep inside: lifted onto short paths first, so the bin can empty and restore it
    try:
        to_trash(path)
        AF.set_size(os.path.abspath(path), size)
        return size
    except TrashError as ex:
        code = ex.code
    except OSError as ex:
        code = getattr(ex, "winerror", None) or getattr(ex, "errno", None) or 0
    if code in DENIED and takeover(path, log):
        try:
            to_trash(path)
            return size
        except OSError as ex:
            code = getattr(ex, "code", code)
    if D.OSK == "w" and code not in IN_USE and has_long(path) and via_short(path, log):
        return size
    try:
        st = RC.lstat(path)
    except OSError:
        left.append((pid, path, "gone", "r_gone"))
        return 0
    if os.path.isdir(RC.ext(path)) and not RC.is_link(st) and depth < 24:
        moved = 0
        for e in RC._scandir(path)[0]:
            p = RC.plain(e.path)
            SC.STATUS.where = p
            moved += move_item(pid, p, _plain_size(p), left, log, depth + 1)
        if not RC._scandir(path)[0]:
            try:
                to_trash(path)                      # everything inside went: the empty folder goes too
            except OSError:
                pass
        return moved
    key = "r_locked" if code in IN_USE else "r_denied" if code in DENIED else "r_gone" if code in (2, 3) else "r_other"
    left.append((pid, path, "Windows code %s" % code, key))
    return 0


def explain_left(left, log, show=12):
    """What did NOT move, each with its full path, why, and what to do about it."""
    if not left:
        return
    say("")
    say("  " + c(TX.t("notmoved_head", n=len(left)), "red"))
    groups = {}
    for pid, path, why, key in left:
        groups.setdefault((key, pid), []).append(path)
    for (key, pid), paths in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        why = TX.t(key, x=_name(pid), age=_age(RC.BUSY_AGE))
        if key == "r_locked":
            why = why.split(":")[0]           # the step to take is the line under the paths
        say("   %s  %s" % (c("%6d" % len(paths), "red"), why + "  (" + _name(pid) + ")"))
        for path in paths[:show]:
            say("            " + c(path, "cyan"))
        if len(paths) > show:
            say("            " + c(TX.t("more_log", n=len(paths) - show, f=log), "gray"))
        say("         " + c("-> " + what_to_do(key, pid, paths), "yellow"))
    say("  " + c(TX.t("full", f=log), "gray"))


def what_to_do(key, pid, paths):
    """The one next step for a group of places that did not move."""
    if key == "r_locked":
        return TX.t("do_locked", x=_name(pid))
    if key == "r_denied":
        if not all(D._under(p, D.HOME) for p in paths):
            return TX.t("do_outside")
        return TX.t("do_denied_admin") if D.is_admin() else TX.t("do_denied")
    return TX.t("do_gone") if key == "r_gone" else TX.t("do_other")


def _has(key, name):
    import winreg
    try:
        winreg.QueryValueEx(key, name)
        return True
    except OSError:
        return False


def bin_room(total):
    """Windows only: -> (bytes the Recycle Bin can still take, its limit) or None. When the bin is full, Windows
    permanently deletes its OLDEST items to make room, so a big clean must warn first."""
    if D.OSK != "w":
        return None
    try:
        import ctypes
        import winreg

        class SHQUERYRBINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]
        info = SHQUERYRBINFO(ctypes.sizeof(SHQUERYRBINFO), 0, 0)
        if ctypes.windll.shell32.SHQueryRecycleBinW(os.path.splitdrive(D.HOME)[0] + "\\", ctypes.byref(info)) != 0:
            return None
        limit = None
        buf = ctypes.create_unicode_buffer(64)        # the home drive's own volume id, e.g. \\?\Volume{GUID}\
        if ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(os.path.splitdrive(D.HOME)[0] + "\\", buf, 64):
            guid = re.search(r"\{[0-9A-Fa-f-]+\}", buf.value)
            if guid:
                key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume" + "\\" + guid.group(0)
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as v:
                        if int(winreg.QueryValueEx(v, "NukeOnDelete")[0] if _has(v, "NukeOnDelete") else 0):
                            return 0, 0               # the bin is switched off: everything would be deleted for good
                        limit = int(winreg.QueryValueEx(v, "MaxCapacity")[0]) * 1024 * 1024
                except OSError:
                    pass
        if not limit:
            limit = shutil.disk_usage(D.HOME).total // 20      # Windows' default: about 5% of the drive
        return max(0, limit - info.i64Size), limit
    except Exception:
        return None


def remove_reg(key, backup_dir):
    """Back up a registry key to a .reg file, then remove it."""
    if sys.platform != "win32":
        raise OSError("the registry exists on Windows only")
    k = key.replace("HKCU\\", "HKEY_CURRENT_USER\\").replace("HKLM\\", "HKEY_LOCAL_MACHINE\\")
    if D.USER_SID and k.startswith("HKEY_CURRENT_USER\\"):
        k = "HKEY_USERS\\" + D.USER_SID + k[len("HKEY_CURRENT_USER"):]
    os.makedirs(backup_dir, exist_ok=True)
    bak = os.path.join(backup_dir, re.sub(r"[^A-Za-z0-9._-]+", "_", k)[-120:] + ".reg")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = fkproc.run(["reg", "export", k, bak, "/y"], capture_output=True, text=True, creationflags=flags)
    if r.returncode != 0:
        raise OSError("backup failed, key left alone")
    r = fkproc.run(["reg", "delete", k, "/f"], capture_output=True, text=True, creationflags=flags)
    if r.returncode != 0:
        raise OSError("Windows refused to remove it")
    return bak


# ---------------------------------------------------------------- main
def ask(prompt):
    """Ctrl+C at any question stops the whole run (never 'the default answer'); a closed input means 'no'."""
    SC.STATUS.clear()
    try:
        while True:
            if SC.LAST_LIST and not SC.LAST_LIST[1]:          # a new full list: say once how to open it
                SC.LAST_LIST[1] = True
                say("  " + c(TX.t("list_hint", f=SC.LAST_LIST[0]), "cyan"))
            ans = asking.read(prompt).strip()
            if ans.lower() == "l" and SC.LAST_LIST:              # L: the full list, every path, to copy from
                say("  " + c(TX.t("list_opened", f=SC.LAST_LIST[0]) if SC.open_file(SC.LAST_LIST[0])
                             else TX.t("list_noopen", f=SC.LAST_LIST[0]), "yellow"))
                continue
            if ans and set(ans) <= {"+"} and SC.zoom(len(ans)):       # + (or ++, +++): bigger letters, ask again
                continue
            if ans and set(ans) <= {"-"} and SC.zoom(-len(ans)):
                continue
            return ans
    except EOFError:
        return ""


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(prog=TOOL)
    ap.add_argument("--level", type=int, choices=sorted(LEVELS) + sorted(EXTRA))
    ap.add_argument("--do", choices=sorted(DO), help="tidy | slate | leftovers | uninstall | packages | models | audit")
    ap.add_argument("--lang", help="en ro es it fr de pt (default: the computer's language)")
    ap.add_argument("--keep-scratch", action="store_true", help="clean slate: keep plans, scratch and tool output")
    ap.add_argument("--cache-only", action="store_true", help="clean slate: caches and logs only")
    ap.add_argument("--include-state", action="store_true", help="clean slate: also app state (can sign you out)")
    ap.add_argument("--include-memory", action="store_true", help="clean slate: also what agents remember about you")
    ap.add_argument("--busy-age", default="1d",
                    help="a running tool keeps what it touched within this time (listed, not moved); default 1d")
    ap.add_argument("--no-script-copy", action="store_true", help="clean slate: do not zip the scripts first")
    ap.add_argument("--capture-undo", metavar="FOLDER",
                    help="fresh start before a capture: put everything in that archive folder back")
    ap.add_argument("--keep-session", action="append", metavar="ID",
                    help="fresh start before a capture: a live session to keep (Zero is kept by itself)")
    ap.add_argument("--remove", help="level 6 without the menu: tool ids, comma separated")
    ap.add_argument("--only")
    ap.add_argument("--older-than", default=None,
                    help="only items unchanged for this long: 30s 10m 24h 7d 4w 12mo 1y (a plain number = days)")
    ap.add_argument("--yes", action="store_true", help="do it without asking (for scripts)")
    ap.add_argument("--preview", action="store_true", help="only show and write the preview, move nothing")
    ap.add_argument("--elevate", action="store_true", help="ask for admin rights (off by default)")
    ap.add_argument("--no-elevate", action="store_true", help="accepted, does nothing")
    ap.add_argument("--pause", action="store_true")
    for hidden in ("--user-home", "--user-appdata", "--user-localappdata", "--user-temp", "--user-sid", "--owner"):
        ap.add_argument(hidden, help=argparse.SUPPRESS)
    ap.add_argument("--user-env", action="append", help=argparse.SUPPRESS)
    ap.add_argument("--elevated", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    ARGV[:] = list(sys.argv[1:] if argv is None else argv)
    if a.capture_undo:                    # the way back needs no map, no menu and no administrator
        return capture_undo(a.capture_undo)
    # Cleaning your own home needs no root; under sudo the Trash and its records would belong to root.
    if D.OSK == "w" and a.elevate and not (a.elevated or D.is_admin()):
        if D.try_elevate(argv, module="fieldkit.aiclean.cleaner"):
            return 10
    D.adopt_user(a)
    try:
        return run(a)
    except KeyboardInterrupt:
        say("")
        say("  " + TX.t("stopped"))
        return 130
    finally:
        if a.pause and not LAST.get("closed"):
            ask("\n  " + TX.t("enter"))


NAMES = {}


def _name(pid):
    return (NAMES.get(pid) or pid).split(" (")[0]


def _age(seconds):
    seconds = int(seconds)
    if seconds >= 3 * 86400:
        return "%dd" % (seconds // 86400)
    if seconds >= 3600:
        return "%dh" % (seconds // 3600)
    return "%dm" % max(1, seconds // 60)


def _places(n):
    return TX.t("place1") if n == 1 else TX.t("places", n=n)


def _shown_of(k, n, f, pad="        "):
    """Every number on screen can be counted on screen: when a list is cut, say how many are shown and where
    the rest are, never a bare '+N'."""
    if n > k:
        say(pad + c(TX.t("shown_of", k=k, n=n, f=f), "gray"))


def show_found(items, prev, limit=60, held=3):
    """On screen: each tool, how much, and EVERY place that would move (a long list says how many it shows),
    so the person can count what the total line says. In-use places: the biggest few, with the count."""
    by = {}
    for i in items:
        by.setdefault(i["pid"], []).append(i)
    if by:
        say("")
        say("  " + c(TX.t("bytool"), "bold"))
    for pid, sub in sorted(by.items(), key=lambda kv: -sum(i["bytes"] for i in kv[1])):
        say("   %s %s  %s" % (c("%-30s" % _name(pid), "white"), c("%10s" % _size_of(sub), "green"),
                              c(_places(len(sub)), "gray")))
        for i in sorted(sub, key=lambda x: -x["bytes"])[:limit]:
            say("        %10s  %s" % (D.human(i["bytes"]), c(i["path"], "cyan")))
        _shown_of(limit, len(sub), prev)
    inuse = list(RC.INUSE.values())
    if inuse:
        say("")
        say("  " + c(TX.t("inuse", age=_age(RC.BUSY_AGE)), "yellow"))
        by = {}
        for pid, port, size in inuse:
            by.setdefault(pid, []).append((size, port))
        for pid, sub in sorted(by.items(), key=lambda kv: -sum(x[0] for x in kv[1])):
            say("   %s %s  %s" % (c("%-30s" % _name(pid), "white"), c("%10s" % D.human(sum(x[0] for x in sub)), "yellow"),
                                  c(_places(len(sub)), "gray")))
            for size, port in sorted(sub, reverse=True)[:held]:
                say("        %10s  %s" % (D.human(size), c(port, "cyan")))
            _shown_of(held, len(sub), prev)


# Why a place stays, in plain words. The engine's reasons (English, in the preview file) -> a sentence the
# person reads in their own language. The first match wins, so the order matters.
REASONS = [("r_live", ("live session you keep",)), ("r_distilled", ("distilled knowledge",)),
           ("r_session", ("session still open",)), ("r_inuse", ("in use now",)),
           ("r_git", ("git",)), ("r_login", ("protected name", "protected data", "secret", "credential")),
           ("r_keep", ("kept on purpose",)), ("r_recent", ("changed recently",)),
           ("r_link", ("link", "junction", "mount", "another drive")), ("r_model", ("model",)),
           ("r_protected", ("protected folder",)), ("r_browser", ("browser",)),
           ("r_db", ("database", "together with conversations")), ("r_shared", ("shared", "next to a tool")),
           ("r_osapp", ("windows app package",)), ("r_pip", ("python package",)),
           ("r_user", ("another user", "outside your home", "system location")),
           ("r_byhand", ("by name only", "check by hand"))]


def reason_key(text):
    low = text.lower()
    for key, words in REASONS:
        if any(w in low for w in words):
            return key
    return "r_other"


def explain_kept(skipped, prev, examples=3):
    """Every place left alone, grouped by WHY, with real paths to check: nobody wonders who protects what."""
    if not skipped:
        return
    groups = {}
    for pid, text in skipped:
        why, _, path = text.rpartition(": ")
        groups.setdefault(reason_key(why or text), []).append((pid, path or text))
    say("")
    say("  " + c(TX.t("kept_head", n=len(skipped)), "magenta"))
    for key, rows in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        say("   %s  %s" % (c("%6d" % len(rows), "magenta"), TX.t(key, age=_age(RC.BUSY_AGE))))
        for pid, path in rows[:examples]:
            say("            %s  %s" % (c(_name(pid), "white"), c(path, "cyan")))
        _shown_of(examples, len(rows), prev, "            ")


def _bin():
    return TX.t("rbin") if D.OSK == "w" else TX.t("trash")


def plan_slate(data, a, only, protected, running, browsers):
    """Clean slate: the surgical recipes, plus scratch/caches/logs/chats of every other AI tool in the catalog.
    Never: programs, settings, logins, extensions, skills, memory, other tools' databases, models."""
    groups = set(RC.DEFAULT_GROUPS)
    if a.cache_only:
        groups = {"cache"}
    if a.keep_scratch:
        groups.discard("scratch")
    if a.include_state:
        groups.add("state")
    if a.include_memory:
        groups.add("memory")
    age = RC.parse_age(a.older_than) if a.older_than else 600      # default: anything touched in the last 10 minutes stays
    cutoff = time.time() - age
    items, kept = RC.recipe_plan(D, groups, only, cutoff, running, protected, browsers, say)
    surgical = set(RC.RECIPE_OWNER.values())
    roles = set()
    if "cache" in groups:
        roles |= set("XL")
    if "scratch" in groups:
        roles |= set("P")
    if "history" in groups:
        roles |= set("S")
    more, skipped, _r = plan(data, 3, only, 0, protected, running, browsers)
    kept.extend(skipped)
    uid = os.getuid() if hasattr(os, "getuid") and D.OSK != "w" else None
    taken = D.Tree(i["path"] for i in items)
    todo = [i for i in more if i["role"] in roles and not (i["pid"] in surgical and i["role"] != "P")
            and not taken.covers(i["path"])]

    def look(i):
        SC.STATUS.tick(where=i["path"])
        try:
            device = RC.lstat(os.path.dirname(i["path"])).st_dev
        except OSError:
            device = None
        return RC.inspect(i["path"], device, cutoff, uid)

    with RC.ThreadPoolExecutor(RC.WORKERS) as pool:
        looked = list(pool.map(look, todo))
    for i, (why, size, files, _n) in zip(todo, looked):
        if why:
            kept.append((i["pid"], why + ": " + i["path"]))
            continue
        i.update(bytes=size, files=files)
        items.append(i)
    out = []
    for i in RC.outermost(items):
        why = keep_inside(i["path"])
        if why:
            kept.append((i["pid"], why + ": " + i["path"]))
        else:
            out.append(i)
    return out, kept


# What an agent is MADE of never moves, whatever a folder's name looks like (a skill called "fieldkit-scratch"
# is a skill, not scratch): skills, rules, memory, commands, hooks, plugins, extensions, agent definitions.
KEEP_PARTS = {"skills", "rules", "memory", "memories", "commands", "hooks", "plugins", "extensions", "agents"}
KEEP_FILES = {"claude.md", "agents.md", "gemini.md", "memory.md", "qwen.md", "kiro.md"}


def keep_inside(path, depth=2):
    """Why a place must stay because it is or holds skills, rules or memory - or None. In TEMP nothing is part
    of an agent (test homes there are copies), so only the place's own name counts there."""
    parts = [x.lower() for x in re.split(r"[\\/]+", path) if x]
    if any(x in KEEP_PARTS for x in parts) or (parts and parts[-1] in KEEP_FILES):
        return "kept on purpose (skills, rules, memory or agent files)"
    temps = [t for t in (D.TOK.get("TEMP"), os.path.join(D.TOK.get("LOCAL") or "", "Temp")) if t]
    if any(D._under(path, t) for t in temps):
        return None
    todo = [(RC.ext(path), 0)]
    while todo:
        d, level = todo.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    low = e.name.lower()
                    if low in KEEP_FILES or (low in KEEP_PARTS and e.is_dir(follow_symlinks=False)):
                        return "kept on purpose (holds skills, rules, memory or agent files inside)"
                    if level + 1 < depth and e.is_dir(follow_symlinks=False):
                        todo.append((e.path, level + 1))
        except OSError:
            continue
    return None


def _size_of(xs):
    return D.human(sum(i["bytes"] for i in xs))


PLANS = {}


def cached_plan(key, make):
    """The menu already worked out each option: picking one reuses that answer instead of checking again."""
    if key not in PLANS:
        PLANS[key] = make()
    res = PLANS[key]
    if AF.TRASHED:                    # a second round: what an earlier round moved is not offered again
        alive = [i for i in res[0] if os.path.lexists(RC.ext(i["path"]))]
        res = (alive,) + tuple(res[1:])
    return res


def _tops(items):
    """Every program an option takes from, biggest first, with its size: never a bare '+5 more'
    (a reader with ADHD or autism is left asking: five what? which ones?)."""
    by = {}
    for i in items:
        by[i["pid"]] = by.get(i["pid"], 0) + i["bytes"]
    top = sorted(by.items(), key=lambda kv: -kv[1])
    return ["%s %s" % (_name(pid), c(D.human(b), "green")) for pid, b in top]


_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _flow(head, parts, indent, sep=" \u00b7 "):
    """Lines of 'head part · part · ...' that fit the window; a wrapped line starts under the first part,
    and no part is ever cut in two."""
    try:
        width = max(40, shutil.get_terminal_size((100, 24)).columns - 1)
    except Exception:
        width = 100
    vis = lambda x: len(_ANSI.sub("", x))
    pad = " " * (indent + vis(head) + 1)
    lines, cur = [], " " * indent + head + " "
    first = True
    for i, p in enumerate(parts):
        piece = p + (sep.rstrip() if i < len(parts) - 1 else "")
        if not first and vis(cur) + 1 + vis(piece) > width:
            lines.append(cur.rstrip())
            cur = pad + piece
        else:
            cur += ("" if first else " ") + piece
        first = False
    lines.append(cur.rstrip())
    return lines


def zoom_keys():
    """The keys that make the letters bigger in this screen (the program cannot do it in Windows Terminal)."""
    return "Cmd" if sys.platform == "darwin" else "Ctrl"


def choose(a, data, only, protected, running, browsers):
    """The main menu: what was found and what each choice frees."""
    provs = [p for p in data["providers"] if p["status"] != "NOT FOUND"]
    present = [p for p in provs if p["status"] == "PRESENT"]
    leftover_ids = {p["id"] for p in provs if p["status"] == "LEFTOVER"}
    say("")
    say("  " + TX.t("found", n=len(provs), p=len(present), l=len(provs) - len(present)))
    say("  " + c(TX.t("close", age=_age(RC.BUSY_AGE)), "gray"))
    say("  " + c(TX.t("zoom_type") if SC.can_zoom() else TX.t("zoom_hint", k=zoom_keys(), z=zoom_keys() + " 0"),
                 "cyan"))
    say("  " + c(TX.t("paths_hint_links") if SC.LINKS else TX.t("paths_hint"), "cyan"))
    say("  " + c(TX.t("checking"), "gray"))
    SC.STATUS.start(TX.t("work_check"))
    tidy = cached_plan("tidy", lambda: plan(data, 1, only, 0, protected, running, browsers))[0]
    slate = cached_plan("slate", lambda: plan_slate(data, a, only, protected, running, browsers))[0]
    leftover_ids |= orphan_ids(data)
    left_only = (only & leftover_ids) if only else leftover_ids
    left = cached_plan("left", lambda: plan(data, 4, left_only, 0, protected, running, browsers,
                                            leftovers=True))[0] if left_only else []
    models = cached_plan("models", lambda: plan(data, 5, only, 0, protected, running, browsers))
    models = [i for i in models[0] if i["role"] == "M"]
    took = SC.STATUS.stop()
    say("  " + c(TX.t("took", t=SC.clock(took)), "gray"))
    tools = ", ".join(sorted(_name(p["id"]) for p in present))
    rows = [("1", "m1", "d1", tidy), ("2", "m2", "d2", slate), ("3", "m3", "d3", left),
            ("4", "m4", "d4", TX.t("tools", n=len(present)) + ": " + tools), ("5", "m5", "d5", None),
            ("6", "m6", "d6", models), ("7", "m7", "d7", None), ("8", "m8", "d8", None), ("9", "m9", "d9", None)]
    say("")
    say("  " + c(TX.t("ask"), "bold"))
    say("")
    for num, m, d, what in rows:
        size = _size_of(what) if isinstance(what, list) else ""
        say("   %s  %s %s" % (c(num, "yellow"), c("%-20s" % TX.t(m), "white"), c(size, "green")))
        for line in TX.t(d).split("\n"):
            say("       " + line.strip())
        if isinstance(what, list) and what:
            for line in _flow(c(TX.t("frm"), "gray"), _tops(what), 7):
                say(line)
        elif isinstance(what, str):
            say("       " + c(what, "gray"))
        say("")
    say("  " + c(TX.t("promise"), "green"))
    say("")
    shown = sorted(r for r in running if not only or r in only)
    if shown:
        held = sum(x[2] for x in RC.INUSE.values())
        say("  " + TX.t("running", x=", ".join(_name(r) for r in shown), b=(" (%s)" % D.human(held)) if held else ""))
        say("")
    valid = {"1": 1, "2": 8, "3": 9, "4": 6, "5": 7, "6": 10, "7": None, "8": 11, "9": 12}
    ans = ask("  " + TX.t("pick")).strip()
    for _ in range(3):                  # a wrong answer asks again; just Enter stops
        if ans == "" or ans in valid:
            break
        say("  " + TX.t("again", a=1, b=9))
        ans = ask("  " + TX.t("pick")).strip()
    pick = valid.get(ans)
    LAST["from7"] = ans == "7"
    LAST["choice"] = ans if ans in valid else ""
    if ans == "7":
        pick = pick_level(data, only, protected, running, browsers)
    return pick


def pick_level(data, only, protected, running, browsers):
    """Choice 7's own list (levels 1-5), with what each would free NOW. After a clean, the next-step menu
    comes back here, so the next level can be taken without going through the main menu."""
    say("")
    for lv in LEVELS:
        items = plan(data, lv, only, 0, protected, running, browsers)[0]
        say("   %s  %s %s" % (c(str(lv), "yellow"), c("%-20s" % TX.t("lv%dn" % lv), "white"),
                              c(_size_of(items), "green")))
        say("       " + TX.t("lv%dd" % lv))
    say("")
    ans = ask("  " + TX.t("pick")).strip()
    return int(ans) if ans in [str(x) for x in LEVELS] else None


class _Peek(io.StringIO):
    """Keeps the map's own progress lines off the screen, but shows the latest one in the live line."""

    def write(self, text):
        line = text.strip()
        if line:
            SC.STATUS.where = line
        return super().write(text)


def pick_language(a, out_dir):
    """The first question, in every language at once: nobody has to know a --lang switch exists."""
    if a.lang:
        return TX.use(a.lang)
    memo = os.path.join(out_dir, "language.txt")
    try:
        with open(memo, encoding="utf-8") as fh:
            saved = fh.read().strip()
    except OSError:
        saved = None
    lang = TX.use(saved)
    if a.yes or not (hasattr(sys.stdin, "isatty") and sys.stdin.isatty()):
        return lang
    names = dict(TX.NATIVE)
    say("")
    say("  " + "   ".join("%s %s" % (c(str(n), "yellow"), c(name, "white") if code == lang else name)
                          for n, (code, name) in enumerate(TX.NATIVE, 1)))
    if SC.can_zoom():
        say("  " + c(TX.t("zoom_type"), "cyan"))       # the very first screen already says how to read it better
    say("  " + c(TX.t("paths_hint_links") if SC.LINKS else TX.t("paths_hint"), "cyan"))
    ans = ask("  " + TX.t("langask", name=names[lang])).strip()
    if ans.isdigit() and 1 <= int(ans) <= len(TX.NATIVE):
        lang = TX.use(TX.NATIVE[int(ans) - 1][0])
    elif ans.lower() in names:
        lang = TX.use(ans.lower())
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(memo, "w", encoding="utf-8") as fh:
            fh.write(lang)
    except OSError:
        pass
    return lang


def run(a):
    SC.enable()
    out_dir = os.path.join(D.out_root(), "map-" + D.OSNAME)
    pick_language(a, out_dir)
    say("")
    say("  %s  -  %s" % (TOOL, D.OS_LABEL[D.OSK]))
    say("  " + TX.t("head", bin=_bin()))
    say("  " + TX.t("admin", a=TX.t("y") if D.is_admin() else TX.t("n"), home=D.HOME))
    say("")
    say("  " + TX.t("mapping"))
    began = time.time()
    SC.STATUS.start(TX.t("work_map"))
    real, sys.stdout = sys.stdout, _Peek()        # the map's own English progress lines stay out of the way
    SC.STATUS.out = real
    try:
        D.main(["--no-open", "--no-elevate", "--out", out_dir])
    except BaseException:
        said, sys.stdout = sys.stdout.getvalue(), real
        SC.STATUS.stop()
        say(said)
        raise
    sys.stdout = real
    SC.STATUS.stop()
    with open(os.path.join(out_dir, "ai_providers_map.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    st = [p["status"] for p in data["providers"]]
    say("  " + TX.t("mapped", s=int(time.time() - began), i=st.count("PRESENT"), l=st.count("LEFTOVER"),
                    f=os.path.join(out_dir, "INDEX.txt")))
    only = set(x.strip() for x in a.only.split(",")) if a.only else None
    running, ok = running_providers()
    protected = protected_roots()
    browsers = running_browser_roots()
    RC.BUSY_AGE = RC.parse_age(a.busy_age) or 0
    NAMES.update({p["id"]: p.get("name") or p["id"] for p in data["providers"]})
    mark_orphans(data)
    if a.remove:
        return run_remove(a, data, out_dir, protected, browsers)
    level = DO.get(a.do) if a.do else a.level
    LAST["out_dir"] = out_dir
    one_shot = bool(level) or a.yes or not (hasattr(sys.stdin, "isatty") and sys.stdin.isatty())
    while True:
        rc = run_level(a, data, out_dir, only, protected, running, browsers, level)
        if rc is None or one_shot:
            LAST["closed"] = rc is None
            return rc or 0
        nxt = after_menu(a)
        if nxt not in ("menu", "levels", "again"):
            LAST["closed"] = True
            return 0
        level = None
        PLANS.clear()
        RC.INUSE.clear()
        running, _ok = running_providers()
        browsers = running_browser_roots()
        if nxt == "levels":                   # back to choice 7's list: what each level frees is measured again
            level = pick_level(data, only, protected, running, browsers)
        elif nxt == "again":                  # the same choice again, measured again (what moved is gone from it)
            level = {"1": 1, "2": 8, "3": 9, "4": 6, "5": 7, "6": 10, "8": 11, "9": 12}.get(LAST.get("choice"))


def run_audit(a, out_dir):
    """Choice 8: every AI trace from Windows and the browsers, read only (ai_cleaner_forensic.py)."""
    SC.STATUS.start(TX.t("work_check"))
    try:
        rows = FX.audit(D)
    finally:
        SC.STATUS.stop()
    say("")
    say("  " + c(TX.t("fx_head"), "bold"))
    if not rows:
        say("  " + TX.t("fx_none"))
        return 0
    areas = [x for x in FX.AREAS if any(r["area"] == x for r in rows)]
    n = {t: sum(r["tone"] == t for r in rows) for t in ("active", "off", "info")}
    say("  " + TX.t("fx_sum", n=len(rows), k=len(areas), a=n["active"], o=n["off"], i=n["info"]))
    f = os.path.join(out_dir, "AI-CHECK-%s.txt" % _dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    lines = [TX.t("fx_head"), TX.t("fx_sum", n=len(rows), k=len(areas), a=n["active"], o=n["off"], i=n["info"])]
    when, prev = FX.last_snapshot(out_dir)
    new, changed, gone = FX.compare(prev or [], rows) if prev is not None else (set(), {}, [])
    cmp_line = TX.t("fx_cmp_head", d=when, n=len(new), k=len(changed), o=len(gone)) if prev is not None \
        else TX.t("fx_cmp_first")
    say("  " + c(cmp_line, "yellow" if new or changed else "gray"))
    lines.append(cmp_line)
    for g in gone:
        say("      %s %s  %s" % (c("[%s]" % TX.t("fx_t_gone"), "green"), g["text"], c(g["path"], "cyan")))
        lines.append("      [%s] %s  %s" % (TX.t("fx_t_gone"), g["text"], g["path"]))
    order = {id(r): k for k, r in enumerate(rows)}
    for area in areas:
        mine = [r for r in rows if r["area"] == area]
        head = "%s (%d)" % (TX.t(area), len(mine))
        say("")
        say("  " + c(head, "bold"))
        lines += ["", head]
        for k, r in enumerate(mine, 1):
            tag = "[%s]" % TX.t({"active": "fx_t_active", "off": "fx_t_off"}.get(r["tone"], "fx_t_info"))
            j = order[id(r)]
            mark = (" [%s]" % TX.t("fx_t_new")) if j in new else (" [%s]" % TX.t("fx_t_changed")) if j in changed else ""
            kw = dict(r["kw"], kinds=" + ".join(TX.t(x) for x in r.get("kinds", [])))
            label = TX.t(r["label"], **kw)
            status = TX.t(r["status"], **kw)
            size = ("   " + D.human(r["bytes"])) if r["bytes"] else ""
            say("   %2d. %s%s %s" % (k, c(tag, {"active": "red", "off": "green"}.get(r["tone"], "gray")),
                                   c(mark, "yellow"), c(label, "white")))
            say("        %s: %s" % (TX.t("fx_w_status"), status))
            lines += ["  %2d. %s%s %s" % (k, tag, mark, label), "        %s: %s" % (TX.t("fx_w_status"), status)]
            if j in changed:
                say("        " + c(TX.t("fx_cmp_was", x=changed[j]), "yellow"))
                lines.append("        " + TX.t("fx_cmp_was", x=changed[j]))
            for key, nkw in r.get("notes", []):
                note = TX.t(key, **nkw)
                say("        %s" % c(note, "yellow" if key in ("fx_o_signed", "fx_o_named") else "gray"))
                lines.append("        " + note)
            if r["path"]:
                say("        %s: %s%s" % (TX.t("fx_w_where"), c(r["path"], "cyan"), c(size, "green")))
                lines.append("        %s: %s%s" % (TX.t("fx_w_where"), r["path"], size))
            files = r.get("files") or []
            for j, (b, path) in enumerate(files):
                lines.append("            %10s  %s" % (D.human(b), path))
                if j < 3:
                    say("            %s  %s" % (c("%10s" % D.human(b), "green"), c(path, "cyan")))
            _shown_of(min(3, len(files)), len(files), f, pad="            ")
            if r["how"] != "fx_h_info":
                how = TX.t(r["how"], **kw)
                say("        %s: %s" % (TX.t("fx_w_how"), c(how, "gray")))
                lines.append("        %s: %s" % (TX.t("fx_w_how"), how))
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        with open(f[:-4] + ".json", "w", encoding="utf-8") as fh:      # what the next check compares with
            json.dump(FX.snapshot(rows, lambda r: TX.t(r["label"], **_kw(r)), lambda r: TX.t(r["status"], **_kw(r))),
                      fh, ensure_ascii=False, indent=0)
        say("")
        say("  " + c(TX.t("fx_list", f=f), "gray"))
    except OSError:
        pass
    if a.preview or a.yes or not (hasattr(sys.stdin, "isatty") and sys.stdin.isatty()):
        return 0                                  # removing is a choice a person makes, one item at a time
    return remove_ai(out_dir, FX.removable(rows))


def _kw(r):
    return dict(r["kw"], kinds=" + ".join(TX.t(x) for x in r.get("kinds", [])))


def _under(path, roots):
    p = os.path.normcase(os.path.abspath(path))
    return any(p == os.path.normcase(os.path.abspath(r)) or p.startswith(os.path.normcase(os.path.abspath(r)) + os.sep)
               for r in roots)


def _set_policy(browser):
    """The browser's own rule: do not download the generative model again. As administrator only (Windows)."""
    import winreg
    key = FX.POLICY[browser]
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
        try:
            old = winreg.QueryValueEx(k, FX.POLICY_VALUE)[0]
        except OSError:
            old = None
        winreg.SetValueEx(k, FX.POLICY_VALUE, 0, winreg.REG_DWORD, 1)
    return "HKLM\\%s\\%s = 1 (before: %s)" % (key, FX.POLICY_VALUE, "not set" if old is None else old)


def _firefox_off(profile):
    """user.js is Firefox's own file for settings a person fixes: browser.ml.enable false switches the AI engine off."""
    f = os.path.join(profile, "user.js")
    line = 'user_pref("browser.ml.enable", false);'
    try:
        with open(f, encoding="utf-8", errors="replace") as fh:
            if line in fh.read():
                return f + "  (already)"
    except OSError:
        pass
    with open(f, "a", encoding="utf-8") as fh:
        fh.write("\n// AI.providers.Cleaner: Firefox's AI engine off\n" + line + "\n")
    return f


def remove_ai(out_dir, rows):
    """Choice 8, second half: the person picks numbers; each item says what goes and what they lose. Only after
    YES, to the Recycle Bin / Trash. Generative models also get the browser's rule against downloading them again."""
    if not rows:
        return 0
    pk = []
    for r in rows:
        kw = _kw(r)
        detail = [r["path"]] + ([TX.t("fx_rm_only", k=len(r["files"]))] if r.get("files") else [])
        detail.append("%s %s" % (TX.t("fx_rm_lose"), TX.t(FX.lose_key(r), **kw)))
        pk.append(dict(kind="item", text=TX.t(r["label"], **kw), size=sum(b for _p, b in FX.targets(r)),
                       detail=detail, lock=""))
    chose = checklist(pk, TX.t("fx_rm_head", n=len(rows), bin=_bin()))
    if chose is not None:
        return remove_ai_picked(out_dir, [rows[k] for k in chose])
    say("")
    say("  " + c(TX.t("fx_rm_head", n=len(rows), bin=_bin()), "bold"))
    for j, r in enumerate(rows, 1):
        kw = _kw(r)
        size = D.human(sum(b for _p, b in FX.targets(r)))
        say("   %s  %s  %s" % (c("%2d" % j, "yellow"), c("%10s" % size, "green"), c(TX.t(r["label"], **kw), "white")))
        say("                    %s" % c(r["path"], "cyan"))
        if r.get("files"):
            say("                    %s" % c(TX.t("fx_rm_only", k=len(r["files"])), "gray"))
        say("                    %s %s" % (TX.t("fx_rm_lose"), c(TX.t(FX.lose_key(r), **kw), "gray")))
    say("")
    ans = ask("  " + TX.t("fx_rm_ask", n=len(rows))).strip()
    return remove_ai_picked(out_dir, [rows[k - 1] for k in FX.parse_pick(ans, len(rows))])


def remove_ai_picked(out_dir, picked):
    """Choice 8 after the pick: the summary with every path, YES, then the Recycle Bin / Trash."""
    if not picked:
        say("  " + TX.t("nothing"))
        return 0
    open_roots = running_browser_roots()
    moves, policies, firefox, held = [], set(), set(), []
    for r in picked:
        for path, b in FX.targets(r):
            if _under(path, open_roots):
                held.append(path)
            else:
                moves.append((path, b))
        if r["label"] in ("fx_b_nano", "fx_b_phi") and r["kw"].get("b_") in FX.POLICY:
            policies.add(r["kw"]["b_"])
        if r["label"] == "fx_f_models":
            firefox.add(FX.firefox_profile(r["path"]))
    say("")
    say("  " + TX.t("fx_rm_sum", n=len(moves), b=D.human(sum(b for _p, b in moves)), bin=_bin()))
    for path, b in moves:
        say("      %s  %s" % (c("%10s" % D.human(b), "green"), c(path, "cyan")))
    for path in held:
        say("      %s  %s" % (c(path, "cyan"), c("- " + TX.t("fx_rm_open"), "yellow")))
    can_policy = D.OSK == "w" and D.is_admin()
    for br in sorted(policies):
        say("  " + (TX.t("fx_rm_policy", b_=br) if can_policy else c(TX.t("fx_rm_nopolicy", b_=br), "yellow")))
    for prof in sorted(firefox):
        say("  " + TX.t("fx_rm_firefox", f=os.path.join(prof, "user.js")))
    if not moves and not (policies and can_policy) and not firefox:
        return 0
    if not TX.is_yes(ask("  " + TX.t("fx_rm_yes", bin=_bin()))):
        say("  " + TX.t("nothing"))
        return 0
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    done, failed, freed = [], [], 0
    for br in sorted(policies) if can_policy else []:
        try:
            done.append("RULE    " + _set_policy(br))
        except Exception as ex:
            failed.append("NO RULE %s  (%s)" % (br, ex))
    for prof in sorted(firefox):
        try:
            done.append("RULE    " + _firefox_off(prof))
        except Exception as ex:
            failed.append("NO RULE %s  (%s)" % (prof, ex))
    for path, b in moves:
        try:
            done.append("MOVED   %s -> %s" % (path, to_trash(path)))
            freed += b
        except Exception as ex:
            failed.append("SKIPPED %s  (%s)" % (path, ex))
    failed.extend("NOT MOVED %s  (browser open)" % p for p in held)
    return finish(out_dir, "AI-REMOVE", stamp, done, failed, freed)


def run_level(a, data, out_dir, only, protected, running, browsers, level):
    """One round: the menu (unless a level was given), then that choice. None = the person chose nothing."""
    if not level:
        level = choose(a, data, only, protected, running, browsers)
        if not level:
            say("  " + TX.t("nothing"))
            return None
    if level == 6:
        return run_remove(a, data, out_dir, protected, browsers)
    if level == 7:
        return run_packages(a, out_dir)
    if level == 11:
        return run_audit(a, out_dir)
    if level == 12:
        return run_capture(a, data, out_dir, only, protected, running, browsers)
    older_days = (RC.parse_age(a.older_than) / 86400.0) if a.older_than else 0
    regs = []
    SC.STATUS.start(TX.t("work_check"))
    if level == 8:
        items, skipped = cached_plan("slate", lambda: plan_slate(data, a, only, protected, running, browsers))
        title = "clean slate"
    elif level == 9:
        left = {p["id"] for p in data["providers"] if p["status"] == "LEFTOVER"} | orphan_ids(data)
        items, skipped, regs = (cached_plan("left", lambda: plan(data, 4, (only & left) if only else left, 0, protected,
                                                                 running, browsers, leftovers=True)) if not older_days else
                                plan(data, 4, (only & left) if only else left, older_days, protected, running, browsers,
                                     leftovers=True))
        title = "leftovers of uninstalled AI tools"
    elif level == 10:
        items, skipped, _r = (cached_plan("models", lambda: plan(data, 5, only, 0, protected, running, browsers))
                              if not older_days else plan(data, 5, only, older_days, protected, running, browsers))
        items = [i for i in items if i["role"] == "M"]
        title = "downloaded models"
        if not a.yes and hasattr(sys.stdin, "isatty") and sys.stdin.isatty():
            SC.STATUS.stop()
            items = pick_models(items, running)
            if not items:
                say("  " + TX.t("rm_none"))
                return 0
    else:
        items, skipped, regs = (cached_plan("tidy", lambda: plan(data, 1, only, 0, protected, running, browsers))
                                if level == 1 and not older_days else
                                plan(data, level, only, older_days, protected, running, browsers))
        title = "level %d (%s)" % (level, LEVELS[level][0])
    SC.STATUS.stop()
    return execute(a, out_dir, level, title, items, skipped, regs)


def lmstudio_loaded(running):
    """Paths of the models LM Studio has loaded right now, from its own `lms ps`. Asked only when LM Studio is
    already running (lms starts its service otherwise). None = cannot tell."""
    if "lm-studio" not in running:
        return None
    for exe in (os.path.join(D.HOME, ".lmstudio", "bin", "lms.exe" if D.OSK == "w" else "lms"),
                os.path.join(D.HOME, ".cache", "lm-studio", "bin", "lms.exe" if D.OSK == "w" else "lms"),
                shutil.which("lms") or ""):
        if not exe or not os.path.isfile(exe):
            continue
        try:
            r = fkproc.run([exe, "ps", "--json"], capture_output=True, text=True, timeout=30, moving=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            rows = json.loads(r.stdout[r.stdout.find("["):] or "[]")
        except Exception:
            continue
        root = os.path.join(D.HOME, ".cache", "lm-studio", "models")
        return [os.path.normcase(os.path.join(root, *str(x.get("path", "")).split("/"))) for x in rows if x.get("path")]
    return None


def lmstudio_last_loaded():
    """When LM Studio last LOADED each model, from its own record (.internal/model-data.json, read only).
    A file's last-read time is not used: antivirus, indexers and LM Studio's own model scan change it."""
    out = {}
    root = os.path.join(D.HOME, ".cache", "lm-studio", "models")
    for f in (os.path.join(D.HOME, ".cache", "lm-studio", ".internal", "model-data.json"),
              os.path.join(D.HOME, ".lmstudio", ".internal", "model-data.json")):
        try:
            rows = json.load(open(f, encoding="utf-8")).get("json") or []
        except (OSError, ValueError, AttributeError):
            continue
        hub = os.path.join(os.path.dirname(os.path.dirname(f)), "hub", "models")
        for key, info in rows:
            ts = (info or {}).get("lastLoadedTimestamp")
            if not ts:
                continue
            parts = str(key).split("/")
            paths = [os.path.join(root, *parts)] if len(parts) >= 3 else []
            if len(parts) == 2:                   # a catalog name (qwen/qwen3.5-9b): its manifest names the files
                try:
                    man = json.load(open(os.path.join(hub, parts[0], parts[1], "manifest.json"), encoding="utf-8"))
                    for dep in man.get("dependencies") or []:
                        for src in dep.get("sources") or []:
                            if src.get("user") and src.get("repo"):
                                paths.append(os.path.join(root, src["user"], src["repo"]))
                except (OSError, ValueError, AttributeError):
                    pass
            for p in paths:
                p = os.path.normcase(p)
                out[p] = max(out.get(p, 0), ts / 1000.0)
    return out


def model_facts(path, loaded_at):
    """What is inside the model folder, and when its runner last loaded it (0 = never, None = no record)."""
    ggufs, n = [], 0
    for _root, _d, files in os.walk(path):
        for f in files:
            n += 1
            if f.lower().endswith(".gguf"):
                ggufs.append(f.lower())
    helper_only = bool(ggufs) and all(g.startswith("mmproj") for g in ggufs)
    here = os.path.normcase(path)
    if _runner(path) != "LM Studio":
        last = None
    else:
        last = max([t for p, t in loaded_at.items() if p == here or p.startswith(here + os.sep)] or [0])
    return last, helper_only, n == 0


def _runner(path):
    low = path.replace("\\", "/").lower()
    for key, name in (("lm-studio", "LM Studio"), ("lmstudio", "LM Studio"), ("/.ollama", "Ollama"),
                      ("huggingface", "Hugging Face"), ("/.kiro", "Kiro"), ("gpt4all", "GPT4All"), ("jan", "Jan")):
        if key in low:
            return name
    return ""


def _model_note(r, now):
    """When a model was last used, or why that is not known; helper files are said."""
    if r["empty"]:
        note = TX.t("md_empty")
    elif r["last"]:
        days = int((now - r["last"]) // 86400)
        note = TX.t("md_last", d=time.strftime("%Y-%m-%d %H:%M", time.localtime(r["last"])),
                    n=TX.t("md_today") if days < 1 else TX.t("md_day1") if days == 1 else TX.t("md_days", n=days))
    elif r["last"] == 0:
        note = TX.t("md_never")
    else:
        note = TX.t("md_unknown")
    if r["helper"]:
        note += "  " + TX.t("md_helper")
    return note


def pick_models(items, running, now=None):
    """Option 6: each model on its own line - which program uses it, when it was last used, whether it is loaded
    right now - oldest first; the person picks which ones go. A loaded model is never offered."""
    now = now or time.time()
    loaded = lmstudio_loaded(running)
    loaded_at = lmstudio_last_loaded()
    rows = []
    for i in items:
        last, helper, empty = model_facts(i["path"], loaded_at)
        here = os.path.normcase(i["path"])
        on = loaded is not None and any(x == here or x.startswith(here + os.sep) for x in loaded)
        rows.append(dict(item=i, last=last, helper=helper, empty=empty, on=on))
    rows.sort(key=lambda r: (r["on"], r["last"] if r["last"] is not None else now))
    if PK.interactive():
        pk = []
        for r in rows:
            i = r["item"]
            who = ", ".join(dict.fromkeys(x for x in (_runner(i["path"]), _name(i["pid"])) if x))
            pk.append(dict(kind="item", text="%s  (%s)" % (os.path.basename(i["path"].rstrip("\\/")), who),
                           size=i["bytes"], detail=[i["path"], _model_note(r, now)],
                           lock=TX.t("md_loaded").strip() if r["on"] else ""))
        picked = checklist(pk, TX.t("md_head", n=len(rows)))
        return [rows[k]["item"] for k in picked]
    say("")
    say("  " + c(TX.t("md_head", n=len(rows)), "bold"))
    if loaded is None:
        say("  " + c(TX.t("md_noask"), "gray"))
    say("")
    offer = []
    for r in rows:
        i = r["item"]
        tag = c("  " + TX.t("md_loaded"), "red") if r["on"] else ""
        num = "  " if r["on"] else "%2d" % (len(offer) + 1)
        if not r["on"]:
            offer.append(i)
        who = ", ".join(dict.fromkeys(x for x in (_runner(i["path"]), _name(i["pid"])) if x))
        base = os.path.basename(i["path"])
        if base.lower() in ("models", "model", "blobs", "hub"):
            base = os.path.join(os.path.basename(os.path.dirname(i["path"])), base)
        say("   %s  %s  %s  %s%s" % (c(num, "yellow"), c("%10s" % D.human(i["bytes"]), "green"),
                                    c(base, "white"), c("(" + who + ")", "gray"), tag))
        say("            " + c(_model_note(r, now), "gray"))
        say("            " + c(i["path"], "cyan"))
    if not offer:
        return []
    say("")
    say("  " + TX.t("md_how"))
    ans = ask("  " + TX.t("rm_ask")).replace(" ", "")
    return [offer[int(x) - 1] for x in dict.fromkeys(ans.split(",")) if x.isdigit() and 1 <= int(x) <= len(offer)]


LAST = {}
ARGV = []


def _ids_for(text):
    """Which AI tool a startup entry belongs to, by its name or program name."""
    text = (text or "").strip()
    if len(text) < 3:
        return []
    low = text.lower()
    exact = [p["id"] for p in D.CAT.PROVIDERS if low in [e.lower() for e in p["exe"]]]
    if exact:
        return exact
    best, hits = 0, []
    for p in D.CAT.PROVIDERS:
        for rx in p["_rx"]:
            for m in rx.finditer(low):
                a, b = m.start(), m.end()
                # a whole word only: "nomic" is GPT4All, "AutonomicMgr" (Lenovo) is not
                if (a and low[a - 1].isalnum()) or (b < len(low) and low[b].isalnum()):
                    continue
                if b - a > best:
                    best, hits = b - a, [p["id"]]
                elif b - a == best and p["id"] not in hits:
                    hits.append(p["id"])
    return hits


def after_menu(a):
    """After a round, in the same window: put everything back, try again, start as administrator, stop AI tools
    starting by themselves, or go back to the main menu. Returns "menu", "close" or "elevated"."""
    while True:
        since = LAST.get("since", 0)
        moved = [r for r in AF.TRASHED if r["t"] >= since - 5]
        left = LAST.get("left") or []
        locked = [x for x in left if x[3] == "r_locked"]
        denied = [x for x in left if x[3] == "r_denied" and D._under(x[1], D.HOME)]
        starts = AF.startup_entries(D, _ids_for)
        opts = []
        if moved:
            opts.append(("undo", TX.t("n_undo", b=D.human(LAST.get("freed") or 0), n=len(moved), bin=_bin())))
        if locked:
            opts.append(("retry", TX.t("n_retry", n=len(locked), x=", ".join(sorted({_name(x[0]) for x in locked})))))
        if denied and D.OSK == "w" and not D.is_admin():
            opts.append(("admin", TX.t("n_admin", n=len(denied))))
        if starts:
            opts.append(("startup", TX.t("n_startup", n=len(starts),
                                         x=", ".join(sorted({_name(e["pid"]) for e in starts})))))
        offs = AF.load_off(LAST.get("out_dir") or "")
        if offs:
            opts.append(("starton", TX.t("n_starton", n=len(offs),
                                         x=", ".join(sorted({_name(e["pid"]) for e in offs})))))
        if LAST.get("from7"):
            opts.append(("levels", TX.t("n_levels")))
        elif LAST.get("choice"):                 # every choice: back to its own list, not only the main menu
            opts.append(("again", TX.t("n_again", n=LAST["choice"], x=TX.t({"1": "m1", "2": "m2", "3": "m3", "4": "m4", "5": "m5", "6": "m6", "8": "m8", "9": "m9"}[LAST["choice"]]))))
        opts.append(("menu", TX.t("n_menu")))
        say("")
        say("  " + c(TX.t("next_head"), "bold"))
        for n, (_k, text) in enumerate(opts, 1):
            say("   %s  %s" % (c(str(n), "yellow"), text))
        say("      " + c(TX.t("n_close"), "gray"))
        ans = ask("  > ")
        if ans == "":
            return "close"
        if not (ans.isdigit() and 1 <= int(ans) <= len(opts)):
            say("  " + TX.t("again", a=1, b=len(opts)))
            continue
        k = opts[int(ans) - 1][0]
        if k in ("menu", "levels", "again"):
            return k
        if k == "undo":
            do_undo()
        elif k == "retry":
            do_retry(locked)
        elif k == "startup":
            do_startup(starts)
        elif k == "starton":
            do_startup(offs, on=True)
        elif k == "admin":
            if D.try_elevate([x for x in ARGV if x not in ("--elevated", "--no-elevate")],
                             module="fieldkit.aiclean.cleaner"):
                say("  " + TX.t("admin_go"))
                return "elevated"
            say("  " + TX.t("admin_no"))


def _append_log(lines):
    log = LAST.get("log")
    if log and lines:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


def do_undo():
    """Everything this round moved goes back to the exact place it came from."""
    since = LAST.get("since", 0)
    SC.STATUS.start(TX.t("working"))
    if D.OSK == "w":
        drives = {os.path.splitdrive(r["given"])[0].upper() for r in AF.TRASHED}
        recs = AF.bin_records_windows(drives, since)
    elif D.OSK == "l":
        recs = AF.trash_records_xdg(os.path.join(D.TOK["XDATA"], "Trash"), since)
    else:
        recs = []
    put, clash, missing = AF.undo(RC.ext, recs, since)
    SC.STATUS.stop()
    back = (LAST.get("freed") or 0) if not clash and not missing else sum(sz for _p, sz in put)
    say("")
    say("  " + c(TX.t("undo_done", n=len(put), b=D.human(back)), "green"))
    for head, rows in (("undo_clash", clash), ("undo_missing", missing)):
        if rows:
            say("  " + c(TX.t(head, bin=_bin()), "red"))
            for p in rows[:12]:
                say("      " + c(p, "cyan"))
            if len(rows) > 12:
                say("      " + c(TX.t("more_log", n=len(rows) - 12, f=LAST.get("log") or "?"), "gray"))
    LAST["freed"] = max(0, (LAST.get("freed") or 0) - back)
    _append_log([""] + ["PUT BACK %s" % p for p, _s in put] + ["NOT PUT BACK (something new is there) %s" % p
                                                                 for p in clash] +
                ["NOT PUT BACK (not in the bin) %s" % p for p in missing])


def do_retry(locked):
    """Once the app is closed: the places it held, again, piece by piece."""
    new_left, lines, got = [], [], 0
    SC.STATUS.start(TX.t("work_move", bin=_bin()), total=len(locked))
    for n, (pid, path, _why, _k) in enumerate(locked, 1):
        SC.STATUS.tick(where=path, done=n)
        if not os.path.lexists(RC.ext(path)):
            continue
        got += move_item(pid, path, _plain_size(path), new_left, lines)
    SC.STATUS.stop()
    LAST["left"] = [x for x in (LAST.get("left") or []) if x not in locked] + new_left
    LAST["freed"] = (LAST.get("freed") or 0) + got
    _append_log([""] + lines + ["NOT MOVED %s  (%s)" % (p, w) for _i, p, w, _k in new_left])
    say("")
    say("  " + c(TX.t("retry_done", b=D.human(got), n=len(locked) - len(new_left), s=len(new_left)), "green"))
    explain_left(new_left, LAST.get("log"))


def do_startup(starts, on=False):
    """AI tools that start by themselves: pick which to switch off (Task Manager's own switch).
    on=True: the ones this cleaner switched off earlier, to switch back on."""
    say("")
    say("  " + c(TX.t("st_on_head" if on else "st_head"), "bold"))
    for n, e in enumerate(starts, 1):
        say("   %s  %-28s %s" % (c(str(n), "yellow"), _name(e["pid"]), e["name"]))
        say("       " + c(e["where"], "cyan"))
        if e["command"] and e["command"] != e["where"]:
            say("       " + c(e["command"], "gray"))
    ans = ask("  " + TX.t("st_on_pick" if on else "st_pick")).replace(" ", "").upper()
    if not ans:
        return
    picks = range(1, len(starts) + 1) if ans in ("A", "ALL", "T", "TOATE") else \
        [int(x) for x in ans.split(",") if x.isdigit() and 1 <= int(x) <= len(starts)]
    ok, lines = [], [""]
    for n in picks:
        e = starts[n - 1]
        try:
            AF.switch_off(D, e, on=on)
            ok.append(e)
            lines.append("STARTUP %s %s  (%s)" % ("ON " if on else "OFF", e["name"], e["where"]))
        except Exception as ex:
            say("  " + c(TX.t("st_fail", x=e["name"], e=ex), "red"))
            lines.append("STARTUP NOT CHANGED %s  (%s)" % (e["name"], ex))
    memo = LAST.get("out_dir")
    if memo and ok:
        (AF.forget_off if on else AF.remember_off)(memo, ok)
    _append_log(lines)
    say("  " + c(TX.t("st_on_done" if on else "st_done", n=len(ok)), "green"))


# what each kind of place is, and what you lose when it goes (explicit keys: every word is checked in every language)
KIND = {"X": ("k_tag_x", "k_lose_x", "ok"), "L": ("k_tag_l", "k_lose_l", "ok"), "P": ("k_tag_p", "k_lose_p", "warn"),
        "M": ("k_tag_m", "k_lose_m", "warn"), "W": ("k_tag_w", "k_lose_w", "warn"), "S": ("k_tag_s", "k_lose_s", "lose"),
        "D": ("k_tag_d", "k_lose_d", "lose"), "C": ("k_tag_c", "k_lose_c", "lose"), "E": ("k_tag_e", "k_lose_e", "lose"),
        "B": ("k_tag_b", "k_lose_b", "lose"), "?": ("k_tag_o", "k_lose_o", "lose")}
RISK_ORDER = {"ok": 0, "warn": 1, "lose": 2}
RISK_COLOR = {"ok": "green", "warn": "yellow", "lose": "red"}


def eff_role(item):
    r"""The kind of a place; one with an unknown name takes the kind of the folder it is in (scratchpad\bench is
    temporary work, Code Cache\electron-preload is cache)."""
    role = item.get("role")
    if role in KIND and role != "?":
        return role
    parts = [x for x in re.split(r"[\\/]+", item.get("path") or "") if x]
    for name in reversed(parts[-7:-1]):
        r = D.role_of(name)
        if r in KIND and r != "?":
            return r
    return "?"


def kind_of(item):
    """(tag, what you lose, risk) of one place."""
    tag, lose, risk = KIND[eff_role(item)]
    return TX.t(tag), TX.t(lose), risk


def lose_summary(items, regs=()):
    """Before YES: what is chosen, by kind, and what you lose - so a person who marked everything still sees it."""
    by = {}
    for i in items:
        by.setdefault(eff_role(i), []).append(i)
    if not by and not regs:
        return
    say("")
    say("  " + c(TX.t("lose_head"), "bold"))
    for role, sub in sorted(by.items(), key=lambda kv: (RISK_ORDER[KIND[kv[0]][2]], -sum(i["bytes"] for i in kv[1]))):
        tag, lose, risk = kind_of(sub[0])
        say("  " + c("%-12s %s, %s" % (tag, _places(len(sub)), D.human(sum(i["bytes"] for i in sub))), RISK_COLOR[risk]))
        say("               " + c(TX.t("lose_you", l=lose), RISK_COLOR[risk] if risk == "lose" else "gray"))
    mine = [i for i in items if KIND[eff_role(i)][2] == "lose"]
    if mine:
        say("")
        say("  !! " + c(TX.t("lose_warn", n=len(mine), b=D.human(sum(i["bytes"] for i in mine)), bin=_bin()), "red"))
    say("  " + c(TX.t("lose_back", bin=_bin()), "gray"))


HELD_WHY = ("in use now by the running tool", "a session still open in the Claude app (not archived)")
FRESH = 15 * 60          # changed in the last 15 minutes: really being written now, never offered


def held_scratch(skipped):
    """Scratch folders (temporary scripts, commands, files an AI made) kept back only because they were touched
    lately or their session is not archived. For a clean slate they can be chosen - on purpose, never by A."""
    out, seen, now = [], set(), time.time()
    cands = [(pid, path, size) for pid, path, size in RC.INUSE.values()]
    for pid, text in skipped:
        why, _, port = text.rpartition(": ")
        if why in HELD_WHY:
            cands.append((pid, _real(port), None))
    for pid, path, size in cands:
        key = os.path.normcase(path)
        if key in seen or eff_role({"path": path, "role": D.role_of(os.path.basename(path))}) != "P":
            continue
        seen.add(key)
        try:
            if now - os.lstat(path).st_mtime < FRESH:
                continue
        except OSError:
            continue
        if size is None:
            size = _size(path) or _plain_size(path)     # measured, never a guessed 0
        out.append({"pid": pid, "path": path, "portable": path, "role": "P", "bytes": size or 0,
                    "status": "PRESENT", "what": None})
    return out


def place_rows(items, regs, skipped):
    """Choices 1, 2, 3 and 7 as one list: every place with its FULL path, under its program (Space on the
    program takes all of it), the registry keys, and - so nothing is hidden - what is in use and what stays and
    why (those cannot be chosen). Returns rows; row["do"] is the item or the registry key."""
    rows = []
    by = {}
    for i in items:
        by.setdefault(i["pid"], []).append(i)
    groups = {}
    for i in items:                                # one heading per program AND kind: what it is is never hidden
        groups.setdefault((i["pid"], eff_role(i)), []).append(i)
    for (pid, role), sub in sorted(groups.items(), key=lambda kv: (RISK_ORDER[KIND[kv[0][1]][2]],
                                                                    -sum(i["bytes"] for i in kv[1]))):
        tag, lose, risk = kind_of(sub[0])
        rows.append(dict(kind="head", text="%s  -  %s  (%s)" % (tag, _name(pid), _places(len(sub))),
                         detail=[TX.t("lose_you", l=lose)]))
        for i in sorted(sub, key=lambda x: -x["bytes"]):
            rows.append(dict(kind="item", text=i["path"], size=i["bytes"], lock="", do=("item", i), tag=tag, risk=risk,
                             detail=[i["path"], TX.t("lose_you", l=lose)] + ([i["what"]] if i.get("what") else []) +
                             [TX.t("pk_tool", x=_name(pid))]))
    if regs:
        rows.append(dict(kind="head", text=TX.t("pk_regs", n=len(regs))))
        for r in regs:
            rows.append(dict(kind="item", text=r["key"], size=0, lock="", do=("regkey", r), tag=TX.t("k_tag_r"), risk="ok",
                             detail=[r["key"], TX.t("pk_reg_note"), TX.t("pk_tool", x=_name(r["pid"]))]))
    held = held_scratch(skipped)
    if held:
        rows.append(dict(kind="head", text=TX.t("held_head", n=len(held)), detail=[TX.t("held_note")]))
        for i in sorted(held, key=lambda x: -x["bytes"]):
            rows.append(dict(kind="item", text=i["path"], size=i["bytes"], lock="", do=("item", i),
                             tag=TX.t("k_tag_p"), risk="lose",
                             detail=[i["path"], TX.t("held_note"), TX.t("pk_tool", x=_name(i["pid"]))]))
    taken = {os.path.normcase(i["path"]) for i in held}
    inuse = sorted((x for x in RC.INUSE.values() if os.path.normcase(x[1]) not in taken), key=lambda x: -x[2])
    skipped = [(pid, text) for pid, text in skipped
               if os.path.normcase(_real(text.rpartition(": ")[2])) not in taken]
    if inuse:
        rows.append(dict(kind="head", text=TX.t("inuse", age=_age(RC.BUSY_AGE))))
        for pid, port, size in inuse:
            rows.append(dict(kind="item", text=port, size=size, detail=[port, TX.t("pk_tool", x=_name(pid))],
                             lock=TX.t("r_inuse", age=_age(RC.BUSY_AGE))))
    if skipped:
        rows.append(dict(kind="head", text=TX.t("kept_head", n=len(skipped))))
        for pid, text in skipped:
            why, _, path = text.rpartition(": ")
            rows.append(dict(kind="item", text=path or text, size=0, detail=[path or text, TX.t("pk_tool", x=_name(pid))],
                             lock=TX.t(reason_key(why or text), age=_age(RC.BUSY_AGE))))
    return rows


def execute(a, out_dir, level, title, items, skipped, regs):
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    prev = os.path.join(out_dir, "CLEAN-PREVIEW-%s.txt" % stamp)
    total = sum(i["bytes"] for i in items)
    L = ["CLEAN PREVIEW - %s - %s" % (title, stamp),
         "%d places, %s, would go to the %s. Registry keys: %d (backed up first)." %
         (len(items), D.human(total), _bin(), len(regs)), ""]
    if level == 8:
        L += ["Kept always: programs, settings, logins, extensions, skills, agent memory, git projects, model files,",
              "anything changed in the last minutes (for a running tool: within --busy-age), anything holding a key or login file.",
              "Every script, patch and note inside what moves is first copied to FRESH-START-SCRIPTS-%s.zip." % stamp, ""]
    for pid in sorted(set(i["pid"] for i in items)):
        sub = [i for i in items if i["pid"] == pid]
        L.append("=== %s  %s" % (pid, D.human(sum(i["bytes"] for i in sub))))
        for i in sorted(sub, key=lambda x: -x["bytes"]):
            L.append("  [%s] %10s  %s%s" % (i["role"], D.human(i["bytes"]), i["path"],
                                            ("   - " + i["what"]) if i.get("what") else ""))
        L.append("")
    if regs:
        L.append("=== registry keys of uninstalled tools (saved to .reg first)")
        L.extend("  %s  %s" % (r["pid"], r["key"]) for r in regs)
        L.append("")
    if RC.INUSE:
        L.append("=== in use now by a running tool (listed and measured, not moved)")
        L.extend("  %s  %10s  %s" % (pid, D.human(size), port) for pid, port, size in
                 sorted(RC.INUSE.values(), key=lambda x: -x[2]))
        L.append("")
    if skipped:
        L.append("=== left alone on purpose")
        L.extend("  %s: %s" % s for s in skipped)
    with open(prev, "w", encoding="utf-8-sig") as fh:
        fh.write("\n".join(L) + "\n")
    picked = None
    if not a.preview and not a.yes and (items or regs):
        rows = place_rows(items, regs, skipped)
        picked = checklist(rows, TX.t("pk_clean", n=len(items) + len(regs), b=D.human(total)))
    if picked is not None:                       # only what the person marked goes on
        items = [rows[k]["do"][1] for k in picked if rows[k]["do"][0] == "item"]
        regs = [rows[k]["do"][1] for k in picked if rows[k]["do"][0] == "regkey"]
        total = sum(i["bytes"] for i in items)
        if not items and not regs:
            say("  " + TX.t("nothing"))
            return 0
        show_found(items, prev, limit=12)
    else:
        show_found(items, prev)
        explain_kept(skipped, prev)
    lose_summary(items, regs)
    say("")
    say("  " + c(TX.t("would", b=D.human(total), n=len(items)), "green") +
        ("  (+%d registry keys)" % len(regs) if regs else ""))
    say("  " + TX.t("preview", f=c(prev, "cyan")))
    room = bin_room(total)
    if room and total > room[0]:
        say("")
        say("  !! " + TX.t("binfull", b=D.human(total), r=D.human(room[0]), m=D.human(room[1]), bin=_bin()))
    if a.preview or not items and not regs:
        say("  " + TX.t("only_preview"))
        return 0
    if not a.yes and not TX.is_yes(ask("  " + TX.t("yes", bin=_bin()))):
        say("  " + TX.t("nothing"))
        return 0
    zipped = None
    if level == 8 and not a.no_script_copy:
        zipped = os.path.join(out_dir, "FRESH-START-SCRIPTS-%s.zip" % stamp)
        if not RC.save_scripts(items, zipped):
            os.remove(zipped)
            zipped = None
    log = os.path.join(out_dir, "CLEAN-LOG-%s.txt" % stamp)
    done, failed, freed, left = [], [], 0, []
    began = time.time()
    SC.STATUS.start(TX.t("work_move", bin=_bin()), total=len(items))
    try:
        for n, i in enumerate(items, 1):
            SC.STATUS.tick(where=i["path"], done=n)
            before = len(left)
            got = move_item(i["pid"], i["path"], i["bytes"], left, done)
            freed += got
            if len(left) == before:
                done.append("MOVED   %s -> %s" % (i["path"], _bin()))
            else:
                done.append("PARTLY  %s  (%s moved, %d pieces stay: see NOT MOVED)" % (i["path"], D.human(got),
                                                                                       len(left) - before))
    except KeyboardInterrupt:          # stopped half way: the log still says exactly what moved
        failed.append("STOPPED by you after %d of %d places; the rest was not touched" % (len(done), len(items)))
        regs = []
    SC.STATUS.stop()
    failed.extend("NOT MOVED %s  (%s)" % (path, why) for _pid, path, why, _k in left)
    for r in regs:
        try:
            bak = remove_reg(r["key"], os.path.join(out_dir, "registry-backup-" + stamp))
            done.append("REMOVED %s  (backup: %s)" % (r["key"], bak))
        except Exception as ex:
            failed.append("SKIPPED %s  (%s)" % (r["key"], ex))
    with open(log, "w", encoding="utf-8-sig") as fh:
        fh.write("CLEAN LOG - %s - %s\n\n" % (title, stamp) + "\n".join(done + [""] + failed) + "\n")
    explain_left(left, log)
    LAST.update(left=left, log=log, since=began, freed=freed)
    say("")
    say("  " + "=" * 64)
    stopped = any(f.startswith("STOPPED") for f in failed)
    say("   " + c(TX.t("done", b=D.human(freed), bin=_bin(), n=len(done), s=len(left)), "green"))
    say("   " + TX.t("took", t=SC.clock(time.time() - began)))
    if stopped:
        say("   " + TX.t("stopped"))
    say("   " + TX.t("undo", bin=_bin()))
    say("   " + TX.t("empty", bin=_bin()))
    if zipped:
        say("   " + TX.t("scripts", f=zipped))
    say("   " + TX.t("log", f=log))
    if level == 8:
        say("   " + TX.t("after"))
    say("  " + "=" * 64)
    return 3 if failed else 0


# ---------------------------------------------------------------- fresh start before a capture
LIVE_WHY = "a live session you keep (Zero), listed and never offered"


def claude_app_roots():
    out = []
    for spec in RC.RECIPES["claude-code"]["roots"]["desktop"]:
        out.extend(RC.expand_root(D, [spec]))
    return out


def _split_kept(kept, keep_ids):
    """-> (kept entries that stay locked, (pid, path) of the sessions the app still lists)."""
    rest, held_paths = [], []
    for pid, text in kept:
        why, _, port = text.rpartition(": ")
        path = _real(port)
        if CAP.keep_hit(path, keep_ids):
            rest.append((pid, LIVE_WHY + ": " + path))
        elif why == HELD_WHY[1]:
            held_paths.append((pid, path))
        else:
            rest.append((pid, text))
    return rest, held_paths


def plan_capture(data, a, only, protected, running, browsers, keep_ids=None):
    """Everything the clean slate takes (chats old and archived, scratch, tool output, logs, caches) with only the
    last 15 minutes in use, plus Fieldkit's old raw events. -> (items, held, kept):
    held = places of sessions the Claude app still lists (offered red, only on purpose);
    kept = (pid, why: path) left alone and shown locked (live sessions you keep, settings, git, ...)."""
    b = argparse.Namespace(**vars(a))
    b.older_than, b.cache_only, b.keep_scratch, b.include_state, b.include_memory = "15m", False, False, False, False
    items, kept = plan_slate(data, b, only, protected, running, browsers)
    if keep_ids is None:
        keep_ids = CAP.live_keep_ids(getattr(a, "keep_session", None) or (), fieldkit=shutil.which("fieldkit"))
    if getattr(keep_ids, "unreadable", False):       # G19.314: Zero's session may be missing from the list: offer nothing
        return [], [], list(kept) + [(i["pid"], "who Zero is could not be read, so nothing is offered: " + i["path"]) for i in items]
    rest, held_paths = _split_kept(kept, keep_ids)
    for i in [i for i in items if CAP.keep_hit(i["path"], keep_ids)]:
        items.remove(i)
        rest.append((i["pid"], LIVE_WHY + ": " + i["path"]))
    cut = time.time() - CAP.FRESH
    held = []
    with RC.ThreadPoolExecutor(RC.WORKERS) as pool:
        looked = list(pool.map(lambda pp: CAP.newest(pp[1]), held_paths))
    for (pid, path), (size, new) in zip(held_paths, looked):
        if new > cut:
            rest.append((pid, "changed recently: " + path))
            continue
        role = eff_role({"path": path, "role": D.role_of(os.path.basename(path))})
        held.append({"pid": pid, "path": path, "portable": path, "role": "S" if role == "?" else role,
                     "bytes": size, "status": "PRESENT", "what": None})
    if not only or "fieldkit" in only:
        fk_items, fk_kept = CAP.fieldkit_plan(CAP.fieldkit_stores(D.HOME, os.environ.get("LOCALAPPDATA")))
        items = items + fk_items
        rest.extend(fk_kept)
    return RC.outermost(items), held, rest


def capture_rows(items, held, kept):
    """The same arrow-key list: free places by program and kind, then the sessions to archive in the app first
    (red, never marked by A), then everything that stays, locked, with its reason."""
    rows = place_rows(items, [], kept)
    at = next((k for k, r in enumerate(rows) if r["kind"] == "head" and k + 1 < len(rows) and rows[k + 1].get("lock")),
              len(rows))
    add = []
    if held:
        add.append(dict(kind="head", text=TX.t("cap_held_head", n=len(held)), detail=[TX.t("cap_held_note")]))
        for i in sorted(held, key=lambda x: -x["bytes"]):
            tag, _lose, _risk = kind_of(i)
            add.append(dict(kind="item", text=i["path"], size=i["bytes"], lock="", do=("item", i), tag=tag,
                            risk="lose", detail=[i["path"], TX.t("cap_held_note"), TX.t("pk_tool", x=_name(i["pid"]))]))
    return rows[:at] + add + rows[at:]


def capture_summary(items):
    """Before YES: each kind, how much, and what you lose - without the Recycle Bin lines (nothing goes there)."""
    by = {}
    for i in items:
        by.setdefault(eff_role(i), []).append(i)
    say("")
    say("  " + c(TX.t("lose_head"), "bold"))
    for role, sub in sorted(by.items(), key=lambda kv: (RISK_ORDER[KIND[kv[0]][2]], -sum(i["bytes"] for i in kv[1]))):
        tag, lose, risk = kind_of(sub[0])
        say("  " + c("%-12s %s, %s" % (tag, _places(len(sub)), D.human(sum(i["bytes"] for i in sub))), RISK_COLOR[risk]))
        say("               " + c(TX.t("lose_you", l=lose), RISK_COLOR[risk] if risk == "lose" else "gray"))


def run_capture(a, data, out_dir, only, protected, running, browsers):
    saved = RC.BUSY_AGE
    RC.BUSY_AGE = CAP.FRESH               # only the last 15 minutes count as "in use"
    try:
        return _run_capture(a, data, out_dir, only, protected, running, browsers)
    finally:
        RC.BUSY_AGE = saved


def _run_capture(a, data, out_dir, only, protected, running, browsers):
    NAMES.setdefault("fieldkit", "Fieldkit")
    RC.INUSE.clear()
    SC.STATUS.start(TX.t("work_check"))
    items, held, kept = plan_capture(data, a, only, protected, running, browsers)
    SC.STATUS.stop()
    base = CAP.desktop(D.HOME)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    say("")
    say("  " + c(TX.t("cap_head"), "bold"))
    say("  " + c(TX.t("cap_why"), "gray"))
    for root, n in sorted(CAP.open_sessions_by_app(claude_app_roots()).items()):
        say("  !! " + c(TX.t("cap_open", n=n, f=root), "yellow"))
    prev = os.path.join(out_dir, "CAPTURE-PREVIEW-%s.txt" % stamp)
    L = ["FRESH START BEFORE A CAPTURE - %s" % stamp,
         "%d places, %s, would MOVE into a new folder in %s (not the Recycle Bin)." %
         (len(items), D.human(sum(i["bytes"] for i in items)), base), ""]
    for i in sorted(items, key=lambda x: (x["pid"], -x["bytes"])):
        L.append("  %-14s [%s] %10s  %s" % (i["pid"], i["role"], D.human(i["bytes"]), i["path"]))
    L += ["", "=== sessions the Claude app still lists: archive them in the app first (move only if marked)"]
    L += ["  %-14s %10s  %s" % (i["pid"], D.human(i["bytes"]), i["path"]) for i in held]
    L += ["", "=== left alone on purpose"] + ["  %s: %s" % k for k in kept]
    with open(prev, "w", encoding="utf-8-sig") as fh:
        fh.write("\n".join(L) + "\n")
    chosen = list(items)                   # without the list: never the held sessions
    if not a.preview and not a.yes and (items or held):
        rows = capture_rows(items, held, kept)
        picked = checklist(rows, TX.t("cap_list", n=len(items) + len(held),
                                      b=D.human(sum(i["bytes"] for i in items + held))))
        if picked is not None:
            chosen = [rows[k]["do"][1] for k in picked if rows[k].get("do") and rows[k]["do"][0] == "item"]
        else:
            show_found(items, prev)
            explain_kept(kept, prev)
    else:
        show_found(items, prev)
        explain_kept(kept, prev)
    if not chosen:
        say("  " + TX.t("nothing"))
        return 0
    total = sum(i["bytes"] for i in chosen)
    capture_summary(chosen)
    say("")
    say("  " + c(TX.t("cap_would", n=len(chosen), b=D.human(total), f=base), "green"))
    say("  " + TX.t("preview", f=c(prev, "cyan")))
    if a.preview:
        say("  " + TX.t("only_preview"))
        return 0
    if not a.yes and not TX.is_yes(ask("  " + TX.t("cap_yes"))):
        say("  " + TX.t("nothing"))
        return 0
    root = CAP.new_root(base)
    os.makedirs(root)
    script = CAP.write_put_back(root, {"script": TX.t("cap_script"), "done": TX.t("cap_back_done"),
                                       "none": TX.t("cap_back_none")})
    with open(os.path.join(root, TX.t("cap_readme_name") + ".txt"), "w", encoding="utf-8-sig") as fh:
        fh.write(TX.t("cap_readme", d=_dt.datetime.now().strftime("%Y-%m-%d %H:%M"), f=os.path.basename(script)) + "\n")
    began = time.time()
    SC.STATUS.start(TX.t("cap_moving"), total=len(chosen))
    stopped = False
    try:
        moved, count, left = CAP.move_all(chosen, root, tick=lambda p, n: SC.STATUS.tick(where=p, done=n))
    except KeyboardInterrupt:          # stopped half way: MANIFEST.tsv still lists exactly what moved
        stopped = True
        done_rows = CAP.read_manifest(root) or []
        moved, count, left = sum(int(r["bytes"] or 0) for r in done_rows), len(done_rows), []
    SC.STATUS.stop()
    log = os.path.join(root, "CAPTURE-LOG-%s.txt" % stamp)
    with open(log, "w", encoding="utf-8-sig") as fh:
        fh.write("NOT MOVED (stays where it was)\n" + "".join("  %s  (%s)\n" % x for x in left))
    marks = CAP.write_marker([root, out_dir], time.time(), count, D.human(moved), root)
    LAST.update(left=[], log=log, since=began, freed=0)
    say("")
    say("  " + "=" * 64)
    say("   " + c(TX.t("cap_done", n=count, b=D.human(moved), f=root, s=len(left)), "green"))
    say("   " + TX.t("took", t=SC.clock(time.time() - began)))
    if stopped:
        say("   " + TX.t("stopped"))
    say("   " + TX.t("cap_undo", f=script))
    say("   " + TX.t("cap_marker", f=marks[-1]))
    say("   " + TX.t("log", f=log))
    say("  " + "=" * 64)
    return 3 if left or stopped else 0


def capture_undo(folder):
    res = CAP.put_back(os.path.abspath(folder))
    if res is None:
        say("  " + TX.t("cap_back_none", f=folder))
        return 1
    back, _size, stayed, log = res
    say("  " + TX.t("cap_back_done", n=back, s=len(stayed), f=log))
    for path, why in stayed[:20]:
        say("     %s  -  %s" % (c(path, "cyan"), why))
    return 3 if stayed else 0


# ---------------------------------------------------------------- level 6: remove whole tools
def tool_bytes(p):
    tops = []
    for x in sorted((f["path"] for f in p["found"]), key=len):
        if not any(D._under(x, t) for t in tops):
            tops.append(x)
    return sum((f.get("bytes") or 0) for f in p["found"] if f["path"] in tops)


def allowed_outside_home(path):
    """macOS apps live in /Applications: in level 6 the .app bundle itself may go to the Trash."""
    return D.OSK == "m" and path.endswith(".app") and os.path.dirname(path) in ("/Applications", os.path.join(D.HOME, "Applications"))


def around_git(path, depth=0):
    """The parts of PATH that hold no git project: a git project and everything above it stays."""
    if os.path.exists(os.path.join(path, ".git")) or depth > 6:
        return []
    out = []
    for e in D.safe_scandir(path):
        if e.is_dir(follow_symlinks=False) and holds(e.path, False):
            out.extend(around_git(e.path, depth + 1))
        else:
            out.append(e.path)
    return out


def plan_remove(data, chosen, protected, browser_roots):
    """Every trace of the CHOSEN tools. A folder that also holds a tool you keep is opened, never taken whole."""
    owners = Owners((f["path"], "*chosen*" if p["id"] in chosen else p["id"], p["status"])
              for p in data["providers"] for f in p["found"])
    items, skipped, done = [], [], []
    for p in data["providers"]:
        pid = p["id"]
        if pid not in chosen:
            continue
        rows = _split_foreign(sorted(p["found"], key=lambda f: len(f["path"])), "*chosen*", owners,
                              skipped=skipped, who=pid)
        for f in rows:
            path, role = f["path"], f["role"]
            if f.get("source") == "sweep" and os.path.isfile(path) and \
                    os.path.normcase(os.path.dirname(path)) == os.path.normcase(D.HOME):
                skipped.append((pid, "a loose file in your home folder, found by its name only - check by hand: " + path))
                continue
            if whole_store(path) != path:
                path, role = whole_store(path), "W"
            portable = path                  # real path on screen, preview and log: it can be pasted anywhere
            if any(D._under(path, c) or os.path.normcase(path) == os.path.normcase(c) for c in done):
                continue
            if any(D._under(path, r) or os.path.normcase(path) == os.path.normcase(r) for r in protected):
                skipped.append((pid, "protected folder (Documents/Desktop/Downloads/projects): " + portable))
                continue
            if pip_owner(path):
                skipped.append((pid, "launcher of the python package %s (pip): %s" % (pip_owner(path), portable)))
                continue
            if outside_user(path) and not allowed_outside_home(path):
                if role == "B" or f.get("source") == "path":
                    continue                      # removed by its package system (the commands above)
                skipped.append((pid, "system location, check by hand: " + portable))
                continue
            if any(D._under(path, r) for r in browser_roots):
                skipped.append((pid, "its browser is open - close it and run again: " + portable))
                continue
            if in_git(path):
                skipped.append((pid, "inside a git project: " + portable))
                continue
            if not os.path.lexists(path):
                continue
            parts = [path]
            if holds(path, False):
                parts = around_git(path)              # take everything next to the git project, never the project
                skipped.append((pid, "git project inside, kept; the rest of the folder goes: " + portable))
            for x in parts:
                if any(D._under(x, c) or os.path.normcase(x) == os.path.normcase(c) for c in done):
                    continue
                done.append(x)
                items.append({"pid": pid, "path": x, "portable": x, "role": role, "status": p["status"],
                              "byname": f.get("source") == "sweep",
                              "bytes": (f.get("bytes") if x == f["path"] else 0) or _size(x)})
        for e in RM.appimage_menu_entries(D, [f["path"] for f in p["found"]]):
            items.append({"pid": pid, "path": e, "portable": e, "role": "C", "status": p["status"],
                          "byname": False, "bytes": os.path.getsize(e)})
    regs = []
    if D.OSK == "w":
        for p in data["providers"]:
            if p["id"] in chosen:
                regs.extend({"pid": p["id"], "key": r["where"], "kind": r["kind"]} for r in p["registry"]
                            if r["kind"] not in ("msix", "service"))
    return items, skipped, regs


def _top_rows(p):
    """The outermost places of a tool (a folder, not every file in it), biggest first."""
    tops = []
    for f in sorted(p["found"], key=lambda f: len(f["path"])):
        if not any(D._under(f["path"], t["path"]) for t in tops):
            tops.append(f)
    return sorted(tops, key=lambda f: -(f.get("bytes") or 0))


def _site(path):
    """'https_build.nvidia.com_0.indexeddb.leveldb' -> 'build.nvidia.com': which website the browser data is from."""
    m = re.match(r"(?i)https?_(.+?)_\d+\.(indexeddb|localstorage)", os.path.basename(path.rstrip("\\/")))
    return m.group(1) if m else ""


def _web_label(path):
    site = _site(path)
    return TX.t("rm_web_site", x=site) if site else TX.t("rm_web")


def removable_tools(data):
    """What choice 4 offers: programs, never model families (those are files a runner such as LM Studio uses:
    choice 6), and never a name with nothing left on this computer to remove."""
    return [p for p in data["providers"] if p["status"] != "NOT FOUND" and p.get("kind") != "model" and
            (p["status"] == "PRESENT" or p["found"] or p.get("registry"))]


def checklist(rows, title):
    """The arrow-key list (ai_cleaner_pick.py). None = this screen cannot read single keys: ask for numbers."""
    if not PK.interactive():
        return None
    SC.STATUS.clear()
    return PK.run(rows, title, TX.t, c, copy=SC.copy_text, opener=SC.open_path)


def _lock(path, protected=(), browsers=(), loaded=None):
    """Why this place cannot be chosen, in the person's language ("" = it can)."""
    here = os.path.normcase(path)
    if any(D._under(path, r) or here == os.path.normcase(r) for r in protected):
        return TX.t(reason_key("protected folder"))
    if in_git(path):
        return TX.t(reason_key("inside a git project"))
    if windows_owned(path) or (outside_user(path) and not allowed_outside_home(path)):
        return TX.t(reason_key("system location"))
    if any(D._under(path, r) for r in browsers):
        return TX.t(reason_key("its browser is open"))
    if loaded and any(x == here or x.startswith(here + os.sep) or here.startswith(x + os.sep) for x in loaded):
        return TX.t("md_loaded").strip()
    return ""


def _real(shown):
    """'%LOCALAPPDATA%\\x' or '~/x' (how Discovery prints a path) -> the real path."""
    m = re.match(r"%([^%]+)%(.*)$", shown)
    if m and os.environ.get(m.group(1)):
        return os.environ[m.group(1)] + m.group(2)
    if shown.startswith("~"):
        return D.HOME + shown[1:]
    return shown


def choice_rows(data, protected=(), browsers=()):
    """Everything choice 4 can offer, as one list: programs, programs that left only traces, and model files.
    Each row: kind head/item, text, size, detail (FULL paths), lock (why not) and what choosing it does."""
    tools = removable_tools(data)
    SC.STATUS.start(TX.t("work_check"))
    plans = {p["id"]: plan_remove(data, {p["id"]}, set(), []) for p in tools}
    try:
        running, _ok = running_providers()
        loaded = lmstudio_loaded(running)
        loaded_at = lmstudio_last_loaded()
    except Exception:
        loaded, loaded_at = None, {}
    SC.STATUS.stop()
    size = lambda p: sum(i["bytes"] for i in plans[p["id"]][0])
    web = lambda p: bool(p["found"]) and all(f.get("source") == "browser" for f in p["found"])
    rows = []
    for head, sub in (("rm_left_head", [p for p in tools if p["status"] == "LEFTOVER" and not web(p)]),
                      ("rm_web_head", [p for p in tools if p["status"] == "LEFTOVER" and web(p)]),
                      ("rm_inst_head", [p for p in tools if p["status"] == "PRESENT"])):
        if not sub:
            continue
        rows.append(dict(kind="head", text=TX.t(head, n=len(sub))))
        for p in sorted(sub, key=lambda p: -size(p)):
            items, skipped, regs = plans[p["id"]]
            detail = []
            for i in sorted(items, key=lambda i: -i["bytes"]):
                site = ("  (" + _web_label(i["path"]) + ")") if _site(i["path"]) else ""
                detail.append("%10s  %s%s" % (D.human(i["bytes"]), i["path"], site))
            detail += ["[registry] " + r["key"] for r in regs]
            if not items and not regs:
                detail.append(TX.t("rm_nothing_moves"))
            for _pid, text in skipped:
                w, _, path = text.rpartition(": ")
                detail.append(TX.t("rm_stays_one", why=TX.t(reason_key(w or text), age=_age(RC.BUSY_AGE)),
                                   p=path or text))
            rows.append(dict(kind="item", text="%s  (%s)" % (_name(p["id"]), _places(len(items))), size=size(p),
                             detail=detail, lock="", do=("tool", p["id"]), leftover=p["status"] == "LEFTOVER"))
    gone = sorted((p for p in data["providers"] if p["status"] == "LEFTOVER" and p.get("kind") != "model"
                   and not p["found"] and not p.get("registry")), key=lambda p: _name(p["id"]))
    if gone:
        rows.append(dict(kind="head", text=TX.t("rm_gone2", n=len(gone))))
        for p in gone:
            traces = RM.record_traces(p)
            recs = [(k, path) for k, path, _w in traces if k and D.OSK == "w"]
            detail = [TX.t({"mui": "rm_tr_mui", "compat": "rm_tr_compat", "ua": "rm_tr_ua"}.get(k, "rm_tr_fw"),
                           p=_real(path)) for k, path, _w in traces]
            detail += [TX.t("rm_tr_marker", p=_real(m)) for m in p.get("project_markers", [])]
            rows.append(dict(kind="item", text="%s  (%s)" % (_name(p["id"]), (TX.t("rm_trace1") if len(detail) == 1 else TX.t("rm_traces", n=len(detail)))),
                             size=0, detail=detail, lock="" if recs else TX.t("rm_lk_traces"),
                             do=("record", p["id"], recs)))
    models = sorted((p for p in data["providers"] if p["status"] != "NOT FOUND" and p.get("kind") == "model"
                     and p["found"]), key=lambda p: -tool_bytes(p))
    if models:
        rows.append(dict(kind="head", text=TX.t("rm_models2", n=sum(len(_top_rows(p)) for p in models))))
        for p in models:
            for f in _top_rows(p):
                path = f["path"]
                if not os.path.lexists(path):
                    continue                         # moved since the map was made: nothing to offer
                what = _web_label(path) if f.get("source") == "browser" else TX.t(
                    {"model-store": "rm_k_model", "sweep": "rm_k_name"}.get(f.get("source"), "rm_k_other"))
                detail = [path, what]
                if _runner(path) == "LM Studio":
                    last, helper, empty = model_facts(path, loaded_at)
                    detail.append(_model_note(dict(last=last, helper=helper, empty=empty), time.time()))
                target = whole_store(path)
                rows.append(dict(kind="item", text="%s: %s  (%s)" % (_name(p["id"]),
                                                                     os.path.basename(path.rstrip("\\/")), what),
                                 size=f.get("bytes") or 0, detail=detail,
                                 lock=_lock(target, protected, browsers, loaded),
                                 do=("model", p["id"], target, f.get("bytes") or 0)))
    return rows


def pick_tools(data, out_dir=".", show=4, protected=(), browsers=()):
    """Choice 4: every program, every program that left only traces, and every model file, in ONE list.
    With arrow keys where the screen allows it, else by numbers. Returns (tool ids, other chosen rows)."""
    rows = choice_rows(data, protected, browsers)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    lst = os.path.join(out_dir, "REMOVE-CHOICES-%s.txt" % stamp)
    L, offer = [], []
    for r in rows:
        if r["kind"] == "head":
            L += ["", "=== " + r["text"]]
            continue
        num = "  " if r["lock"] else "%2d" % (len(offer) + 1)
        if not r["lock"]:
            offer.append(r)
        L.append("%s  %10s  %s%s" % (num, D.human(r["size"]) if r["size"] else "", r["text"],
                                     ("  - " + r["lock"]) if r["lock"] else ""))
        L.extend("        " + d for d in r["detail"])
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(lst, "w", encoding="utf-8-sig") as fh:
            fh.write("\n".join(L) + "\n")
    except OSError:
        pass
    picked = checklist(rows, TX.t("rm_head", bin=_bin()))
    if picked is not None:
        chosen = [rows[k] for k in picked]
    else:
        say("")
        say("  " + c(TX.t("rm_head", bin=_bin()), "bold"))
        n = 0
        for r in rows:
            if r["kind"] == "head":
                say("")
                say("  " + c(r["text"], "magenta"))
                continue
            num = "  " if r["lock"] else "%2d" % (n + 1)
            n += 0 if r["lock"] else 1
            say("   %s  %s  %s" % (c(num, "yellow"), c("%10s" % (D.human(r["size"]) if r["size"] else ""), "green"),
                                   c(r["text"], "gray" if r["lock"] else "white")))
            for d in r["detail"][:show]:
                say("                " + c(d, "cyan"))
            _shown_of(show, len(r["detail"]), lst, "                ")
            if r["lock"]:
                say("                " + c(TX.t("pk_locked", why=r["lock"]), "gray"))
        say("")
        say("  " + c(TX.t("full", f=lst), "gray"))
        say("")
        say("  " + TX.t("rm_how"))
        ans = ask("  " + TX.t("rm_ask")).strip()
        if ans.upper() == "L":
            chosen = [r for r in offer if r.get("leftover")]
        else:
            chosen = [offer[k - 1] for k in FX.parse_pick(ans.replace(",", " "), len(offer))]
    return ({r["do"][1] for r in chosen if r["do"][0] == "tool"}, [r["do"] for r in chosen if r["do"][0] != "tool"])

def wait_closed(chosen):
    while True:
        running, _ok = running_providers()
        busy = sorted(chosen & running)
        if not busy:
            return True
        say("")
        say("  " + TX.t("rm_close", x=", ".join(_name(b) for b in busy)))
        if ask("  " + TX.t("rm_closed")).strip().upper() == "Q":
            return False


def reg_exists(key):
    if sys.platform != "win32":
        return False
    k = key.replace("HKCU\\", "HKEY_CURRENT_USER\\").replace("HKLM\\", "HKEY_LOCAL_MACHINE\\")
    if D.USER_SID and k.startswith("HKEY_CURRENT_USER\\"):
        k = "HKEY_USERS\\" + D.USER_SID + k[len("HKEY_CURRENT_USER"):]
    return fkproc.run(["reg", "query", k], capture_output=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0


def run_remove(a, data, out_dir, protected, browsers):
    known = {p["id"] for p in data["providers"]}
    if a.remove:
        chosen, extra = set(x.strip() for x in a.remove.split(",")) & known, []
    else:
        chosen, extra = pick_tools(data, out_dir, protected=protected, browsers=browsers)
    if not chosen and not extra:
        say("  " + TX.t("rm_none"))
        return 0
    if chosen and not a.preview and not a.yes and not wait_closed(chosen):
        say("  " + TX.t("rm_nothing"))
        return 0
    cache = {}
    acts = {p["id"]: RM.uninstall_actions(D, p, cache) for p in data["providers"] if p["id"] in chosen}
    items, skipped, regs = plan_remove(data, chosen, protected, browsers)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    total = sum(i["bytes"] for i in items)
    bin_ = "Recycle Bin" if D.OSK == "w" else "Trash"
    n_acts = sum(len(v) for v in acts.values())
    if not n_acts and not items and not regs and not extra:
        say("")
        say("  " + c(TX.t("rm_empty", x=", ".join(sorted(_name(x) for x in chosen))), "yellow"))
        for _pid, text in skipped:
            w, _, path = text.rpartition(": ")
            say("      %s  %s" % (c(path or text, "cyan"), c("- " + TX.t(reason_key(w or text), age=_age(RC.BUSY_AGE)), "gray")))
        if any(windows_owned(t.rpartition(": ")[2]) for _p, t in skipped) and not D.is_admin():
            say("  " + TX.t("rm_need_admin"))
        return 0
    L = ["REMOVE PREVIEW - %s - %s" % (", ".join(sorted(chosen)), stamp),
         "Step A: %d uninstall commands. Step B: %d places, %s, to the %s. Step C: %d registry keys (backed up first)."
         % (n_acts, len(items), D.human(total), bin_, len(regs)),
         "Lines marked (by name) were found by their name only: check them.", ""]
    for pid in sorted(chosen):
        L.append("=== %s" % pid)
        for x in acts.get(pid, []):
            L.append("  [uninstall] %s\n              %s" % (x["what"], x["cmd"] if x["shell"] else " ".join(x["cmd"])))
        for i in sorted((i for i in items if i["pid"] == pid), key=lambda i: -i["bytes"]):
            L.append("  [%s] %10s  %s%s" % (i["role"], D.human(i["bytes"]), i["path"], "  (by name)" if i["byname"] else ""))
        for r in regs:
            if r["pid"] == pid:
                L.append("  [registry] %s" % r["key"])
        L.append("")
    models = [x for x in extra if x[0] == "model"]
    records = [x for x in extra if x[0] == "record"]
    for x in models:
        L.append("  [model] %10s  %s" % (D.human(x[3]), x[2]))
    for x in records:
        L.extend("  [Windows record] %s: %s" % (x[1], path) for _k, path in x[2])
    if skipped:
        L.append("=== left alone on purpose")
        L.extend("  %s: %s" % s for s in skipped)
    prev = os.path.join(out_dir, "REMOVE-PREVIEW-%s.txt" % stamp)
    with open(prev, "w", encoding="utf-8-sig") as fh:
        fh.write("\n".join(L) + "\n")
    say("")
    if chosen:
        say("  " + TX.t("rm_sum", x=", ".join(sorted(_name(x) for x in chosen)), a=n_acts, b=D.human(total),
                        n=len(items), r=len(regs)))
    if models:
        say("  " + c(TX.t("rm_x_models", n=len(models), b=D.human(sum(x[3] for x in models)), bin=_bin()), "bold"))
        for x in models:
            say("      %10s  %s" % (D.human(x[3]), c(x[2], "cyan")))
    if records:
        say("  " + c(TX.t("rm_x_records", n=sum(len(x[2]) for x in records)), "bold"))
        for x in records:
            for _k, path in x[2]:
                say("      %s  %s" % (_name(x[1]), c(_real(path), "cyan")))
    say("  " + TX.t("rm_list", f=prev))
    if a.preview:
        say("  " + TX.t("rm_prev"))
        return 0
    if not a.yes and not TX.is_yes(ask("  " + TX.t("rm_yes", bin=_bin()))):
        say("  " + TX.t("rm_nothing"))
        return 0
    done, failed, freed = [], [], 0
    for pid in sorted(acts):
        for x in acts[pid]:
            say("  " + TX.t("rm_un", x=x["what"]))
            try:
                RM.run_action(x)
                done.append("UNINSTALLED %s" % x["what"])
            except Exception as ex:
                failed.append("NOT UNINSTALLED %s  (%s)" % (x["what"], ex))
    for x in models:
        if not os.path.lexists(x[2]):
            done.append("GONE    %s (already not there: nothing to move)" % x[2])
            continue
        try:
            done.append("MOVED   %s -> %s" % (x[2], to_trash(x[2])))
            freed += x[3]
        except Exception as ex:
            failed.append("SKIPPED %s  (%s)" % (x[2], ex))
    for x in records:
        for kind, path in x[2]:
            try:
                names = RM.forget_record(D, kind, path, os.path.join(out_dir, "registry-backup-" + stamp))
                done.append(("FORGOT  %s (%d Windows record(s), backed up)" % (path, len(names))) if names else
                            "GONE    %s (Windows has no record of it any more)" % path)
            except Exception as ex:
                failed.append("KEPT    %s  (%s)" % (path, ex))
    for i in items:
        if not os.path.lexists(i["path"]):
            continue                              # the uninstaller already took it
        try:
            done.append("MOVED   %s -> %s" % (i["path"], to_trash(i["path"])))
            freed += i["bytes"]
        except Exception as ex:
            failed.append("SKIPPED %s  (%s)" % (i["path"], ex))
    for r in regs:
        if not reg_exists(r["key"]):
            continue
        try:
            done.append("REMOVED %s  (backup: %s)" % (r["key"], remove_reg(r["key"], os.path.join(out_dir, "registry-backup-" + stamp))))
        except Exception as ex:
            failed.append("SKIPPED %s  (%s)" % (r["key"], ex))
    return finish(out_dir, "REMOVE", stamp, done, failed, freed)


# ---------------------------------------------------------------- level 7: package-system leftovers
def run_packages(a, out_dir):
    say("")
    say("  " + TX.t("pk_ask"))
    acts, trash = RM.orphan_actions(D)
    trash = [(p, w) for p, w in trash if not in_git(p)]
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    sizes = {p: _size(p) for p, _w in trash}
    total = sum(x["bytes"] for x in acts) + sum(sizes.values())
    bin_ = "Recycle Bin" if D.OSK == "w" else "Trash"
    L = ["PACKAGE LEFTOVERS PREVIEW - %s" % stamp,
         "%d package-system commands (they remove for good; install again to get something back)," % len(acts),
         "%d folders to the %s. About %s (sizes a package system does not report count as ?)." % (len(trash), bin_, D.human(total)), ""]
    for x in acts:
        L.append("  [command] %10s  %s\n                         %s" % (D.human(x["bytes"]) if x["bytes"] else "?", x["what"],
                                                                     x["cmd"] if x["shell"] else " ".join(x["cmd"])))
    for p, w in trash:
        L.append("  [to bin]  %10s  %s  -  %s" % (D.human(sizes[p]), p, w))
    prev = os.path.join(out_dir, "PACKAGES-PREVIEW-%s.txt" % stamp)
    with open(prev, "w", encoding="utf-8-sig") as fh:
        fh.write("\n".join(L) + "\n")
    say("")
    if acts:
        say("  " + c(TX.t("pk_cmds", n=len(acts)), "bold"))
    for k, x in enumerate(acts):
        if k < 12:
            say("   %10s  %s" % (D.human(x["bytes"]) if x["bytes"] else "?", x["what"]))
    _shown_of(12, len(acts), prev, "   ")
    if trash:
        say("  " + c(TX.t("pk_dirs", n=len(trash), bin=_bin()), "bold"))
    for k, (p, w) in enumerate(trash):
        if k < 12:
            say("   %10s  %s" % (D.human(sizes[p]), c(p, "cyan")))
    _shown_of(12, len(trash), prev, "   ")
    say("")
    say("  " + c(TX.t("pk_sum", a=len(acts), n=len(trash), b=D.human(total)), "green"))
    say("  " + TX.t("rm_list", f=prev))
    if a.preview or not acts and not trash:
        say("  " + TX.t("rm_prev"))
        return 0
    if not a.yes and not TX.is_yes(ask("  " + TX.t("pk_yes"))):
        say("  " + TX.t("rm_nothing"))
        return 0
    done, failed, freed = [], [], 0
    for x in acts:
        say("  " + TX.t("pk_run", x=x["what"]))
        try:
            RM.run_action(x)
            done.append("DONE    %s" % x["what"])
            freed += x["bytes"]
        except Exception as ex:
            failed.append("FAILED  %s  (%s)" % (x["what"], ex))
    for p, w in trash:
        try:
            done.append("MOVED   %s -> %s" % (p, to_trash(p)))
            freed += sizes[p]
        except Exception as ex:
            failed.append("SKIPPED %s  (%s)" % (p, ex))
    return finish(out_dir, "PACKAGES", stamp, done, failed, freed)


def finish(out_dir, kind, stamp, done, failed, freed):
    log = os.path.join(out_dir, "%s-LOG-%s.txt" % (kind, stamp))
    with open(log, "w", encoding="utf-8-sig") as fh:
        fh.write("%s LOG - %s\n\n" % (kind, stamp) + "\n".join(done + [""] + failed) + "\n")
    say("")
    if failed:
        say("  " + c(TX.t("fin_fail", n=len(failed)), "red"))
        for x in failed[:12]:
            say("      " + c(x, "cyan"))
        _shown_of(12, len(failed), log, "      ")
    say("  " + "=" * 64)
    say("   " + TX.t("fin_done", b=D.human(freed), bin=_bin(), n=len(done), s=len(failed)))
    say("   " + TX.t("fin_empty", bin=_bin()))
    say("   " + TX.t("fin_log", f=log))
    say("  " + "=" * 64)
    return 0 if not failed else 3


if __name__ == "__main__":
    sys.exit(main())
