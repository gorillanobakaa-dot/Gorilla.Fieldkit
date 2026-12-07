"""fieldkit find [words]: say what you want to do and see what Fieldkit has for it. Runs the fieldkit-find program
(rust/fieldkit-find) on a list made from Fieldkit's own metadata. It finds and explains; it never runs what it found.
With no words it asks. Searching FILES is `fieldkit size find`."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.desk import findlist

EXE = "fieldkit-find.exe" if sys.platform == "win32" else "fieldkit-find"
HELP = """fieldkit find                 asks what you want to do, in your own words
fieldkit find WORDS           up to three results
fieldkit find --json WORDS    the same as one short JSON line (under 512 bytes), for a model or a script
fieldkit find --show ID       one result in full, with the command that explains it
To search files: fieldkit size find"""


def home() -> Path:
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Fieldkit"
    return Path.home() / ".cache" / "fieldkit"


def find_binary() -> Path | None:
    """This checkout's own build first: it belongs to this list's format."""
    built = findlist.ROOT / "rust" / "fieldkit-find" / "target" / "release" / EXE
    if built.is_file():
        return built
    hit = shutil.which("fieldkit-find")
    if hit:
        return Path(hit)
    installed = home() / "bin" / EXE if sys.platform == "win32" else Path.home() / ".local" / "bin" / EXE
    return installed if installed.is_file() else None


def install(ctx=None) -> dict:
    """Copy this checkout's build to the folder every checkout looks in. The last stage of the emerge recipe."""
    built = findlist.ROOT / "rust" / "fieldkit-find" / "target" / "release" / EXE
    folder = home() / "bin" if sys.platform == "win32" else Path.home() / ".local" / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    new = folder / (EXE + ".fieldkit-new")
    shutil.copy2(built, new)
    os.replace(new, folder / EXE)
    return {"ok": True, "installed": str(folder / EXE)}

def main(argv: list[str]) -> int:
    if argv[:1] in (["--help"], ["-h"]):
        print(HELP)
        return 0
    exe = find_binary()
    if exe is None:
        print("The search program is not built here.\nNEXT: python -m fieldkit emerge run fieldkit-find"
              + (" --var exe=.exe" if sys.platform == "win32" else ""), file=sys.stderr)
        return 1
    if argv:
        option = {"--json": "--compact", "--show": "--inspect", "--stdio": "--stdio"}.get(argv[0])
        argv = [option, *argv[1:]] if option else ["--words", *argv]
    snapshot = findlist.fresh(home() / "fieldkit-find.tsv")
    sys.stdout.flush()
    return fkproc.call([str(exe), "--snapshot", str(snapshot), *argv], stdin=sys.stdin, stdout=sys.stdout,
                       stderr=sys.stderr)
