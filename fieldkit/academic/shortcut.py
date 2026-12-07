"""A "Fieldkit Academic" shortcut that opens the numbered menu: on the desktop and in the Start menu (Windows) or the
applications list (Linux).

    fieldkit academic shortcut            make them (again: they are rewritten the same way)
    fieldkit academic shortcut --check    which exist and where they point; changes nothing
    fieldkit academic shortcut --remove   remove them: only shortcuts named Fieldkit Academic that open this menu
    fieldkit find --shortcut              the same for "Find with Fieldkit", which opens the search

From the academic harness this generalises (make_shortcuts.py, 2026-10-10), without its one student's names and
icons. A shortcut is only ever removed when it is this tool's own: its name and the command it runs both match.
"""
import os
import shlex
import subprocess
from fieldkit import proc as fkproc
import sys
from pathlib import Path

from ..core import settings

NAME = "Fieldkit Academic"
ARGS = "-m fieldkit academic menu"
# name, file name on Linux, what it runs, comment, menu category, the command that makes it
ACADEMIC = (NAME, "fieldkit-academic", ARGS, "The academic tools, as a numbered menu", "Education", "fieldkit academic shortcut")
FIND = ("Find with Fieldkit", "fieldkit-find", "-m fieldkit find", "Say what you want to do, in your own words", "Utility",
        "fieldkit find --shortcut")


def _python():
    """pythonw has no console; the menu needs one, so python.exe."""
    return sys.executable


def places(home=None, platform=None, link=ACADEMIC):
    home = Path(home or Path.home())
    if (platform or sys.platform) == "win32":
        appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        return [home / "Desktop" / f"{link[0]}.lnk",
                appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{link[0]}.lnk"]
    if (platform or sys.platform) == "darwin":                  # Finder opens a .command file in Terminal
        return [home / "Desktop" / f"{link[0]}.command"]
    return [home / "Desktop" / f"{link[1]}.desktop",
            home / ".local" / "share" / "applications" / f"{link[1]}.desktop"]


def command_file(link, python=None, root=None):
    return f"#!/bin/sh\ncd {shlex.quote(str(root or settings.ROOT))} && exec {shlex.quote(python or _python())} {link[2]}\n"

def desktop_entry(python=None, root=None, link=ACADEMIC):
    return ("[Desktop Entry]\nType=Application\nName=" + link[0] + f"\nComment={link[3]}\n"
            f"Exec={python or _python()} {link[2]}\nPath={root or settings.ROOT}\nTerminal=true\nCategories={link[4]};\n")


def _ps_link(path, python, root, link=ACADEMIC):
    q = lambda s: "'" + str(s).replace("'", "''") + "'"
    return (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({q(path)}); "
            f"$s.TargetPath = {q(python)}; $s.Arguments = {q(link[2])}; $s.WorkingDirectory = {q(root)}; "
            f"$s.Description = {q(link[3])}; $s.Save()")


def _target_of_lnk(path, run=fkproc.run):
    r = run(["powershell", "-NoProfile", "-Command",
             f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{str(path)}'); $s.TargetPath + ' ' + $s.Arguments"],
            capture_output=True, text=True)
    return (r.stdout or "").strip()


def ours(path, run=fkproc.run, link=ACADEMIC):
    p = Path(path)
    if not p.is_file():
        return False
    if p.suffix in (".desktop", ".command"):
        return link[2] in p.read_text(encoding="utf-8", errors="replace")
    return link[2] in _target_of_lnk(p, run)


def make(home=None, platform=None, run=fkproc.run, link=ACADEMIC):
    made = []
    for p in places(home, platform, link):
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix in (".desktop", ".command"):
            p.write_text(desktop_entry(link=link) if p.suffix == ".desktop" else command_file(link), encoding="utf-8", newline="\n")
            p.chmod(0o755)
        else:
            r = run(["powershell", "-NoProfile", "-Command", _ps_link(p, _python(), settings.ROOT, link)],
                    capture_output=True, text=True)
            if r.returncode != 0:
                return {"ok": False, "made": [str(x) for x in made], "error": (r.stderr or "").strip()[:200],
                        "next": "run it again from a normal (not administrator) window"}
        made.append(p)
    return {"ok": True, "made": [str(x) for x in made], "next": f"double-click {link[0]} on the desktop"}


def check(home=None, platform=None, run=fkproc.run, link=ACADEMIC):
    rows = [{"path": str(p), "exists": p.is_file(), "ours": ours(p, run, link)} for p in places(home, platform, link)]
    return {"ok": all(r["exists"] and r["ours"] for r in rows), "shortcuts": rows,
            "next": "nothing to do" if all(r["exists"] for r in rows) else link[5]}


def remove(home=None, platform=None, run=fkproc.run, link=ACADEMIC):
    removed, kept = [], []
    for p in places(home, platform, link):
        if p.is_file() and ours(p, run, link):
            p.unlink()
            removed.append(str(p))
        elif p.is_file():
            kept.append(str(p))
    return {"ok": True, "removed": removed, "kept_not_ours": kept, "next": "done"}
