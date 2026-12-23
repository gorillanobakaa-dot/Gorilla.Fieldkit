"""The ready-made gorilla-audit programs that come with Fieldkit (audit_bin/), for a computer without Rust.

The same as findbin.py (it does the work; this file only names the other crate, folder and programs):
.github/workflows/audit-binaries.yml builds them, `fieldkit emerge run gorilla-audit-packaged` brings them here."""
from __future__ import annotations

from functools import partial
from pathlib import Path

from fieldkit.desk import findbin

ROOT = findbin.ROOT
CRATE = "rust/gorilla-audit"
WORKFLOW = "audit-binaries"
FOLDER = Path(__file__).with_name("audit_bin")
PROGRAMS = ("windows-x64/gorilla-audit.exe", "linux-x64/gorilla-audit", "macos-x64/gorilla-audit",
            "macos-arm64/gorilla-audit")

sha256 = findbin.sha256
manifest = findbin.manifest
fingerprint = partial(findbin.fingerprint, crate=CRATE)
here = partial(findbin.here, programs=PROGRAMS)
store = partial(findbin.store, crate=CRATE, programs=PROGRAMS)

def packaged(folder: Path = FOLDER, root: Path = ROOT, name: str | None = None) -> tuple[Path | None, str]:
    """(the program for this computer, "") when its hash and its sources match, else (None, why not)."""
    return findbin.packaged(folder, root, here() if name is None else name, CRATE)

def fetch(ctx=None, run: str = "", src: str = "") -> dict:
    """Emerge stage: take the programs of one successful audit-binaries run built from this checkout's sources."""
    return findbin.fetch(ctx, run, src, WORKFLOW, CRATE, PROGRAMS, "audit_bin")
