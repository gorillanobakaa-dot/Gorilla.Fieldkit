"""e2e: the real `fieldkit win-kb` entry point on this OS: index a folder, find with an address, pack, prove. No network."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

d = Path(tempfile.mkdtemp())
art = d / "mine" / "docs" / "win32" / "desktop-src" / "fs" / "createfile.md"
art.parent.mkdir(parents=True)
art.write_text("---\ntitle: CreateFile function\n---\n\n# CreateFile function\n\nCreates or opens a file or I/O device. " + "word " * 20, encoding="utf-8")
env = dict(os.environ, FIELDKIT_WINKB_DIR=str(d / "data"))


def fk(*a, expect=0):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "win-kb", *a], capture_output=True, text=True, env=env)
    print(r.stdout, r.stderr)
    assert r.returncode == expect, f"{a}: exit {r.returncode}, wanted {expect}"
    return r


fk("find", "createfile", expect=3)                       # nothing installed: it says how, exit 3
fk("get", "--local", str(d / "mine"))
hits = json.loads(fk("find", "open", "a", "file", "--json").stdout)["results"]
assert hits and hits[0]["url"] == "https://learn.microsoft.com/windows/win32/fs/createfile", hits
fk("sources")
fk("status")

# fix recipes (G9.17)
assert "win-kb fix preview crash-dumps" in fk("find", "crash", "dump", expect=3).stdout
fk("fix", "list")
fk("fix", "preview", "crash-dumps")
if sys.platform != "win32":
    assert "not-this-platform" in fk("fix", "apply", "crash-dumps", expect=3).stdout
elif os.environ.get("GITHUB_ACTIONS"):                  # a throwaway runner (administrator): the real change and back
    for fix in ("crash-dumps", "print-spooler-off"):    # registry values, then a service through sc.exe
        before = fk("fix", "preview", fix).stdout
        fk("fix", "apply", fix)
        fk("fix", "verify", fix)
        fk("fix", "undo", fix)
        assert fk("fix", "preview", fix).stdout == before, f"{fix}: not as before after undo"
print("PASS: win-kb e2e")
