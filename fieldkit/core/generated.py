"""Generated files are built, not committed (plan G11.44, GitHub fast path G4, 2026-12-11).

    fieldkit ci generated build [--missing]   write them (fk gen)
    fieldkit ci generated check               exit 3 when git tracks one of them (CI)
    fieldkit ci generated heal                an older branch still carries one: take it out of git, then build

Why: cmdtree.json, aliases_generated.yaml and platform_index.json changed in 48 to 73 commits in 3 days. GitHub runs no
merge driver, so any two pull requests that added a command conflicted. They are derived from the code, so each machine
builds its own: at the first command after a clone, after a pull or branch switch (hooks/post-merge), and in CI.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# in this order: the short names are written from the command tree
FILES = ("fieldkit/core/cmdtree.json", "fieldkit/desk/aliases_generated.yaml", "fieldkit/desk/platform_index.json")
BUSY = "FIELDKIT_GENERATING"


def _put(path, text):
    """Replace in one step, only when the content differs: a reader never sees half a file."""
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return True


def _quiet():
    """Some parsers start a program for their help; it writes to the real terminal, past sys.stdout. Point the two
    file descriptors at nothing while a file is made. -> the call that puts them back."""
    sys.stdout.flush()
    sys.stderr.flush()
    saved = [(fd, os.dup(fd)) for fd in (1, 2)]
    null = os.open(os.devnull, os.O_WRONLY)
    for fd, _ in saved:
        os.dup2(null, fd)
    os.close(null)

    def back():
        for fd, copy in saved:
            os.dup2(copy, fd)
            os.close(copy)

    return back


def build_here(missing_only=False):
    """Write this checkout's generated files, in this process. -> the paths written."""
    import contextlib
    import io

    os.environ[BUSY] = "1"
    try:
        from .. import aliases
        from . import cmdtree, platform_gate

        def index():
            import json
            return json.dumps(platform_gate.build_index(platform_gate.public_tools()), indent=1, ensure_ascii=False) + "\n"

        makers = (lambda: cmdtree.render(cmdtree.generate()), aliases.generated_text, index)
        done = []
        for rel, make in zip(FILES, makers):
            path = ROOT / rel
            if missing_only and path.is_file():
                continue
            # Some parsers read the command tree while the tree is walked, so a first build from nothing is incomplete
            # (the whole `academic` branch was missing in CI): make it again until it no longer changes.
            for _ in range(3):
                back = _quiet()
                try:
                    with contextlib.redirect_stdout(io.StringIO()):     # parsers that print their help while walked
                        text = make()
                finally:
                    back()
                changed = _put(path, text)
                cmdtree._CACHE.clear()
                if changed and rel not in done:
                    done.append(rel)
                if not changed or rel != FILES[0]:
                    break
        return done
    finally:
        os.environ.pop(BUSY, None)


def ensure(run=None, root=None):
    """The cheap call at start-up: three existence checks; builds once, in one child process, when a file is missing."""
    root = Path(root or ROOT)
    if os.environ.get(BUSY) or all((root / rel).is_file() for rel in FILES):
        return False
    if run is None:
        from fieldkit import proc
        run = proc.run
    # One plain line for a person at a terminal. A pipe (CI, a model, a script that reads both streams) gets none: its
    # parser would see the line in front of the JSON.
    if sys.stderr.isatty():
        print("fieldkit: building the generated files (once after a clone) ...", file=sys.stderr)
    r = run([sys.executable, "-m", "fieldkit.core.generated", "build", "--missing"], cwd=str(root),
            env=dict(os.environ, **{BUSY: "1"}), capture_output=True, text=True, timeout=600)
    if r.returncode:
        print(f"fieldkit: generated files NOT built (run: fk gen): {(r.stderr or r.stdout)[-300:]}", file=sys.stderr)
    return r.returncode == 0


def _git(root, *args, run=None):
    if run is None:
        from fieldkit import proc
        run = proc.run
    r = run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60)
    return r.returncode, [x for x in r.stdout.splitlines() if x]


def tracked(root=None, run=None):
    return _git(root or ROOT, "ls-files", "--", *FILES, run=run)[1]


def heal(root=None, run=None):
    """-> the files taken out of git: a branch cut before this change conflicts on them once (modify/delete)."""
    root = root or ROOT
    found = sorted(set(tracked(root, run)))
    if found:
        _git(root, "rm", "--cached", "--quiet", "--force", "--", *found, run=run)
    return found


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(prog="fieldkit ci generated", description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["build", "check", "heal"], help="build: write them; check: exit 3 when git "
                    "tracks one; heal: take them out of git and build")
    ap.add_argument("--missing", action="store_true", help="build: only the files that are not there")
    a = ap.parse_args(argv)
    if a.action == "check":
        found = tracked()
        if found:
            print("generated files are committed: " + ", ".join(found) + "\nNEXT: python -m fieldkit ci generated heal, then commit")
            return 3
        print("generated files: none is committed")
        return 0
    if a.action == "heal":
        print("taken out of git: " + (", ".join(heal()) or "none"))
    done = build_here(a.missing)
    print("built: " + (", ".join(done) or "all current"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
