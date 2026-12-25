"""Run one script out of a kit folder: `fieldkit kit NAME` lists the scripts, `fieldkit kit NAME SCRIPT [args]` runs one, `fieldkit kit NAME menu` picks by number.

A script is run by its kind: .py with this Python, .ps1 with PowerShell, .sh with bash, .cmd/.bat with cmd (Windows).
"""
from fieldkit import asking
import os
import shutil
import sys
from fieldkit.readable import err as _readable_err

from fieldkit import proc as fkproc

KINDS = (".py", ".ps1", ".sh", ".cmd", ".bat")

def scripts(folder):
    out = []
    for root, _dirs, files in os.walk(folder):
        if "__pycache__" in root:
            continue
        for f in files:
            if f.lower().endswith(KINDS) and f != "__init__.py" and f != "__main__.py":
                out.append(os.path.relpath(os.path.join(root, f), folder).replace("\\", "/"))
    return sorted(out)

def command(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        return [sys.executable, path]
    if ext == ".ps1":
        shell = shutil.which("pwsh") or shutil.which("powershell")
        return [shell, "-NoProfile", "-File", path] if shell else None
    if ext == ".sh":
        return ["bash", path]
    if ext in (".cmd", ".bat"):
        return ["cmd", "/c", path] if sys.platform == "win32" else None
    return None

def menu(folder, names, read=asking.read):
    """Numbered menu: a person types a number (no names, no model); 0 or empty quits."""
    for i, n in enumerate(names, 1):
        print(f"  {i:3}  {n}")
    try:
        pick = read("Number to run (0 = quit): ").strip()
    except EOFError:
        pick = ""
    if not pick.isdigit() or not 1 <= int(pick) <= len(names):
        print("NEXT: nothing run; type a number from the list")
        return 0
    return main(folder, [names[int(pick) - 1]])

def main(folder, argv, doc=""):
    names = scripts(folder)
    if argv and argv[0] == "menu":
        return menu(folder, names)
    if not argv or argv[0] in ("-h", "--help", "list"):
        print(doc.strip() + "\n")
        for n in names:
            print("  " + n)
        print("NEXT: pass a script name, then its own arguments")
        return 0
    want = argv[0].replace("\\", "/")
    hits = [n for n in names if n == want or os.path.splitext(n)[0] == want or os.path.basename(n) == want]
    if len(hits) != 1:
        _readable_err(f"no single script named {argv[0]}\nNEXT: run without arguments to list them")
        return 2
    cmd = command(os.path.join(folder, hits[0]))
    if cmd is None:
        print(f"not-this-platform: {hits[0]} cannot run on this system")
        return 0
    return fkproc.run([*cmd, *argv[1:]]).returncode
