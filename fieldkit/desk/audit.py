"""fieldkit audit ...: runs the gorilla-audit program (rust/gorilla-audit) with the same arguments, so nobody has
to cd into target/release. Looks on PATH (gorilla-audit, then ga only if it is ours), then the Fieldkit bin folder,
then this checkout's release build. Not found: says how to build it (fieldkit emerge run gorilla-audit)."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from fieldkit import proc as fkproc

EXE = "gorilla-audit.exe" if sys.platform == "win32" else "gorilla-audit"


def find_binary() -> Path | None:
    hit = shutil.which("gorilla-audit")
    if hit:
        return Path(hit)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        cands = [Path(base) / "Fieldkit" / "bin" / EXE] if base else []
    else:
        cands = [Path.home() / ".local" / "bin" / EXE]
    cands.append(Path(__file__).resolve().parents[2] / "rust" / "gorilla-audit" / "target" / "release" / EXE)
    return next((c for c in cands if c.is_file()), None)


def main(argv: list[str]) -> int:
    exe = find_binary()
    if exe is None and ("--help" in argv or "-h" in argv):
        print("fieldkit audit md PATH | sessions find|export|scan ID | deps scan|check|plan|install|list | "
              "read|explain|git PATH | audit PATH | status|resume|report|evidence [RUN]")
        print("Runs gorilla-audit; build it with: python -m fieldkit emerge run gorilla-audit")
        return 0
    if exe is None:
        print("gorilla-audit is not built here.\nNEXT: python -m fieldkit emerge run gorilla-audit, "
              "then rust/gorilla-audit/target/release/gorilla-audit install (puts `ga` on PATH)", file=sys.stderr)
        return 1
    if argv[:1] == ["docs"]:
        from fieldkit.desk import auditdocs
        return auditdocs.main(argv[1:], exe)
    sys.stdout.flush()
    # nowindow.prepare() starts children without a console: hand ours over so output and the typed yes reach it
    command = [str(exe), *(a for a in argv if a not in ("--guard", "--review-tools"))]
    if "--review-tools" in argv:      # the review toolkit Fieldkit carries; it reads a copy of the changed files
        command += ["--review-tool", str(Path(__file__).resolve().parents[2] / "toolbox" / "code-review-toolkit" / "code_review.py")]
    if "--guard" in argv:             # heat and memory are the guard's work; the program only limits its own workers
        command = [sys.executable, "-m", "fieldkit", "guard", "--", *command]
    return fkproc.call(command, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr)
