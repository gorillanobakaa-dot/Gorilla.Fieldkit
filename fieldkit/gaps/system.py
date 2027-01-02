# Version: 1.0.0 · 2027-01-02
"""What Fieldkit has registered with this computer that a new computer would not get: timers, programs that start with
the computer, entries of the right-click menu, ready programs.

Owner, 2 January 2027: "every time we're publishing a new version the user will get everything". The one list is
fieldkit/portable/manifest.yaml: an item there is set up for everybody, a line under `left_out` says why not. `fieldkit
ship release-ready` asks this before a tag is made, so a thing that exists only on the computer that publishes is named.
"""
import os
import re
import sys
from pathlib import Path

from fieldkit.core.settings import load_yaml

OURS = re.compile(r"fieldkit|gorilla", re.I)
RUNS = {".exe", ".cmd", ".bat", ".ps1", ".dll"}
#: where Windows keeps the right-click entries of a person: files, folders, drives, the empty space, the Recycle Bin
MENUS = ("*", "AllFilesystemObjects", "Directory", r"Directory\Background", "DesktopBackground", "Drive", "Folder",
         r"CLSID\{645FF040-5081-101B-9F08-00AA002F954E}")


FIX_ICONS = r"Software\Classes\DesktopBackground\shell\GorillaFixIcons"       # fieldkit/icons/iconkit.py FIX_KEY


def manifest():
    from .. import portable
    return load_yaml(portable.MANIFEST.read_text(encoding="utf-8"))


def _many(value):
    return [value] if isinstance(value, str) else list(value or ())


def task_names(doc=None):
    """Every name a timer or service of ours has in a system's own list: those a new computer gets, and those the
    manifest leaves out with a reason."""
    from ..portable import machine
    doc = doc or manifest()
    jobs = [machine.job_of(it) for it in doc["items"] if it.get("timer")]
    named = [t for x in doc["items"] + doc["left_out"] for t in _many(x.get("task"))]
    return {str(n).lower() for n in [j[k] for j in jobs for k in ("task", "unit", "label")] + named}


def delivered_task(name, known):
    return any(k in name.lower() for k in known)


def ours(name, runs):
    """Is this entry Fieldkit's? The person's own folder may be called anything, `gorilla-fan` too: its name does not count."""
    for home in (str(Path.home()), str(Path.home()).replace("\\", "/")):
        runs = re.sub(re.escape(home), "", str(runs), flags=re.I)
    return bool(OURS.search(f"{name} {runs}"))


def starters():
    """-> [(name, what runs)] of what starts when a person signs in, outside the timers."""
    from ..who import startup
    found = startup.run_keys() + startup.startup_folders() if sys.platform == "win32" else startup.desktop_files()
    return [(e["name"], e["runs"]) for e in found]


def entry_runs(key):
    """-> what a right-click entry of this person starts; OSError when there is none. Not winreg.QueryValue: it refuses an
    expandable text, so an entry that was there read as missing on the first new Windows (2 January 2027)."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key + r"\command") as k:
        return winreg.QueryValueEx(k, "")[0]


def menu_entries():
    """-> [(name, command)] of every right-click entry this person has (Windows; elsewhere there is none of ours)."""
    if sys.platform != "win32":
        return []
    import winreg
    out = []
    for kind in MENUS:
        top = rf"Software\Classes\{kind}\shell"
        for name in _keys(winreg, top):
            try:
                out.append((name, entry_runs(rf"{top}\{name}")))
            except OSError:
                out.append((name, ""))
    return out


def _keys(winreg, path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return []


def delivered_menus():
    from ..desk import ownership, recyclebin, size_install
    return {k.rsplit("\\", 1)[1] for k in (*ownership.KEYS, *recyclebin.KEYS, size_install.RECYCLE_BIN_VERB, FIX_ICONS)}


def own_programs(path=None):
    """-> the programs of ours that a person can start by name, from every folder on the PATH."""
    out = set()
    for d in dict.fromkeys((os.environ.get("PATH", "") if path is None else path).split(os.pathsep)):
        try:
            names = [e.name for e in os.scandir(d) if d and OURS.search(e.name) and e.is_file() and _starts(e)]
        except OSError:
            continue
        out.update(names)
    return sorted(out)


def _starts(entry):
    if sys.platform == "win32":
        return Path(entry.name).suffix.lower() in RUNS
    return os.access(entry.path, os.X_OK)


def delivered_programs():
    from ..desk import readybin
    return {p["name"] for p in readybin.listed()["programs"]} | {"fieldkit", "fieldkit-find", "gorilla-audit"}


def scan_startup(bd):
    from .. import gaps
    return [gaps._gap("startup", name, f"`{name}` starts when you sign in here; no new computer gets it",
                      "set it up through an item of fieldkit/portable/manifest.yaml, or name it in gaps.yaml by_design")
            for name, runs in starters() if ours(name, runs) and not gaps._ok("startup", name, bd)]


def scan_menus(bd):
    from .. import gaps
    have = delivered_menus()
    return [gaps._gap("menu", name, f"the right-click entry `{name}` is here; no new computer gets it",
                      "set it up through an item of fieldkit/portable/manifest.yaml, or name it in gaps.yaml by_design")
            for name, runs in dict.fromkeys(menu_entries())
            if ours(name, runs) and name not in have and not gaps._ok("menu", name, bd)]


def scan_programs(bd):
    from .. import gaps
    have = delivered_programs()
    return [gaps._gap("program", name, f"the program `{name}` is here; no new computer gets it",
                      "add it to fieldkit/desk/ready_programs.json, or name it in gaps.yaml by_design")
            for name in own_programs() if Path(name).stem not in have and not gaps._ok("program", name, bd)]


#: the kinds of gap that mean "a new user misses this" (a note of an agent or a lock left behind is a fault of this computer)
NEW_USER = ("voice", "hook", "plugin", "skill", "task", "startup", "menu", "program")


def release_row(found=None):
    """Asked before a tag is made -> (ok, what to say)."""
    from .. import gaps
    found = gaps.scan() if found is None else found
    lost = [g for g in found if g["kind"] in NEW_USER]
    if lost:
        return False, "a new user would not get: " + "; ".join(g["what"] for g in lost)
    return True, "this computer has nothing of Fieldkit that a new user would not get"
