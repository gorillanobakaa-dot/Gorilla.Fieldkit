"""fieldkit audit ...: runs the gorilla-audit program (rust/gorilla-audit) with the same arguments, so nobody has
to cd into target/release. Looks on PATH (gorilla-audit, then ga only if it is ours), then the Fieldkit bin folder,
then this checkout's release build. Not found: says how to build it (fieldkit emerge run gorilla-audit)."""
from __future__ import annotations

import functools
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from fieldkit import proc as fkproc, readable

EXE = "gorilla-audit.exe" if sys.platform == "win32" else "gorilla-audit"


def find_binary() -> Path | None:
    return next(iter(binaries()), None)


def knows(exe: Path, command: str) -> bool:
    """Does this copy have the command? An installed copy can be older than this Fieldkit."""
    try:
        r = fkproc.run([str(exe), "schema"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
        return any(c.split()[:1] == [command] for c in json.loads(r.stdout)["commands"])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return False


def binaries() -> list[Path]:
    """Every copy here, in the order they are tried."""
    hit = shutil.which("gorilla-audit")
    first = [Path(hit)] if hit else []
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        cands = [Path(base) / "Fieldkit" / "bin" / EXE] if base else []
    else:
        cands = [Path.home() / ".local" / "bin" / EXE]
    cands.append(Path(__file__).resolve().parents[2] / "rust" / "gorilla-audit" / "target" / "release" / EXE)
    ready = packaged()[0]                    # then the ready program that came with Fieldkit (hash and sources checked)
    from fieldkit.desk import auditbin
    kept = auditbin.kept()                   # last: the one a published release brought (hash checked)
    return first + [c for c in cands if c.is_file()] + ([ready] if ready else []) + ([kept] if kept else [])


@functools.lru_cache(maxsize=1)
def packaged() -> tuple[Path | None, str]:
    """The ready program for this computer (auditbin), checked once per run: (path, "") or (None, why not)."""
    from fieldkit.desk import auditbin
    return auditbin.packaged()


def update_itself(command: str, build=None, source=None) -> Path | None:
    """A person at a terminal is never handed a build command (owner, 2026-12-20: `fk relapse FILE` answered "older
    than this command" with two developer steps). Rebuild the program from the installed source, once, and say so.
    -> the copy that now knows COMMAND, or None."""
    from fieldkit.hookd import hookprogram
    tree = source() if source else _source_tree()
    if tree is None or not hookprogram.has_cargo():
        return None
    print("The audit program here is older than this command. Updating it now, once; this takes a few minutes.",
          file=sys.stderr, flush=True)
    if (build or hookprogram.build)(tree, recipe="gorilla-audit") != 0:
        return None
    return next((c for c in binaries() if knows(c, command)), None)


def _bring() -> tuple[Path | None, str]:
    """A copy made with git: the program of the newest release, fetched once (auditbin.bring)."""
    from fieldkit.desk import auditbin
    return auditbin.bring(say=functools.partial(print, file=sys.stderr, flush=True))


def _newest(exe: Path | None) -> Path | None:
    """The copy to run: EXE; with none here, or one a release brought before this Fieldkit was made, the program of the
    newest release. None = there is none, and the reason was said."""
    from fieldkit.desk import auditbin
    if exe is not None:
        return (_bring()[0] or exe) if auditbin.old(exe) else exe
    why = packaged()[1]
    if "damaged" in why:                      # a program whose hash differs from the manifest is never run
        readable.err(f"The ready audit program is not run: {why}.\nNEXT: fk installed sync")
        return None
    if "no ready program is made" in why:
        print("No ready audit program is made for this kind of computer; the Python reader still answers "
              "where one exists.", file=sys.stderr)
    else:
        exe, why = _bring()
        if exe is not None:
            return exe
        print(f"The ready program could not be fetched: {why}", file=sys.stderr)
    print("gorilla-audit is not built here.\nNEXT: python -m fieldkit emerge run gorilla-audit, "
          "then rust/gorilla-audit/target/release/gorilla-audit install (puts `ga` on PATH)", file=sys.stderr)
    return None


def ready() -> Path | None:
    """The program for a command that has no other reader; None after the reason was said."""
    return _newest(find_binary())


def _source_tree() -> Path | None:
    """The Fieldkit tree whose rust/gorilla-audit this Fieldkit was made from: this checkout, else the installed one."""
    here = Path(__file__).resolve().parents[2]
    if (here / "rust" / "gorilla-audit").is_dir() and (here / ".git").exists():
        return here
    from fieldkit.core import installed
    tree = installed.locate()
    return tree if tree and (tree / "rust" / "gorilla-audit").is_dir() else None


def main(argv: list[str]) -> int:
    if argv[:1] in (["relapse"], ["again"]):           # a screen for a person; the program's own verbs pass through
        from fieldkit.desk import relapse
        return relapse.main(argv[1:], run=engine)
    return engine(argv)


def engine(argv: list[str]) -> int:
    exe = find_binary()
    if exe is not None and argv[:1] == ["relapse"] and not knows(exe, "relapse"):
        exe = next((c for c in binaries()[1:] if knows(c, "relapse")), None)
        if exe is None:
            exe = update_itself("relapse") or _bring()[0]
        if exe is None:
            print("The audit program here is older than this command, and it could not update itself.\n"
                  "NEXT: fk installed sync   (brings Fieldkit and its programs up to date; then run the same command)",
                  file=sys.stderr)
            return 1
    if exe is None and ("--help" in argv or "-h" in argv):
        print("fieldkit audit md PATH | sessions find|export|scan ID | deps scan|check|plan|install|list | "
              "read|explain|git PATH | audit PATH | status|resume|report|evidence [RUN]")
        print("Runs gorilla-audit; build it with: python -m fieldkit emerge run gorilla-audit")
        return 0
    exe = _newest(exe)
    if exe is None:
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
    roots = written_paths(argv)
    if "--dry" in argv or "--dry-run" in argv or not roots:
        code = fkproc.call(command, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr)
    else:
        from fieldkit.method import undo
        with undo.record("tool-run", roots, what="gorilla-audit (the files it wrote or replaced)"):
            code = fkproc.call(command, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr)
    if argv[:2] == ["deps", "install"] and code == 0 and "--dry" not in argv:
        from fieldkit.method import undo
        undo.record_final("tool-run", "you installed programs with gorilla-audit deps (remove them with the package manager)")
    return code


def written_paths(argv: list[str]) -> list[str]:
    """What the program may write over: the --out, --plan and --ledger files you name, and the two copies `install` puts in the
    bin folder. Everything else it writes is a new file in its own state folder (nothing there is replaced)."""
    roots = []
    for i, a in enumerate(argv[:-1]):
        if a in ("--out", "--plan", "--ledger"):
            roots.append(argv[i + 1])
    if argv[:1] == ["install"]:
        base = os.environ.get("LOCALAPPDATA")
        d = Path(base) / "Fieldkit" / "bin" if sys.platform == "win32" and base else Path.home() / ".local" / "bin"
        ext = ".exe" if sys.platform == "win32" else ""
        roots += [str(d / f"gorilla-audit{ext}"), str(d / f"ga{ext}")]
    return roots
