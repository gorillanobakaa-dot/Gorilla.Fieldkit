"""The ready-made gorilla-audit programs that come with Fieldkit (audit_bin/), for a computer without Rust.

A release builds them itself, from its own sources, and puts them into its zip: `python -m fieldkit.desk.auditbin BUILT`
(.github/workflows/release.yml). They are never committed: every change of the crate would add about 9 MB to the repository.

The same as findbin.py (it does the work; this file only names the other crate, folder and programs):
.github/workflows/audit-binaries.yml builds them, `fieldkit emerge run gorilla-audit-packaged` brings them here."""
from __future__ import annotations

import sys
from functools import partial
from pathlib import Path

from fieldkit import proc as fkproc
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

def into_tree(built: Path, root: Path = ROOT, run: str = "") -> str:
    """The programs just built (one folder per system) join the files of this checkout; the git tree that holds all of
    them, for `git archive`. Nothing is committed. Raises when one program is missing: a release never ships without."""
    folder = Path(root) / "fieldkit" / "desk" / "audit_bin"
    done = store(Path(built), folder, root, run)
    if not done["ok"]:
        raise SystemExit(f"audit programs: {done['detail']}")
    git = partial(fkproc.run, cwd=root, capture_output=True, text=True, check=True)
    where = folder.relative_to(root).as_posix()
    git(["git", "add", "-f", "--", where])
    git(["git", "update-index", "--chmod=+x", "--", *(f"{where}/{name}" for name in PROGRAMS)])
    return git(["git", "write-tree"]).stdout.strip()


if __name__ == "__main__":
    print(into_tree(Path(sys.argv[1]), run=" ".join(sys.argv[2:])))
