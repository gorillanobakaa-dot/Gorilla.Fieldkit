"""Generated files are built, not committed (plan G11.44, GitHub fast path G4, 2026-12-11).

    fieldkit ci generated build [--missing]   write them (fk gen)
    fieldkit ci generated check               exit 3 when git tracks one of them (CI)
    fieldkit ci generated heal                an older branch still carries one: take it out of git, then build

Why: cmdtree.json, aliases_generated.yaml and platform_index.json changed in 48 to 73 commits in 3 days. GitHub runs no
merge driver, so any two pull requests that added a command conflicted. They are derived from the code, so each machine
builds its own: at the first command after a clone, after a pull or branch switch (hooks/post-merge), and in CI.
"""
import contextlib
import os
import sys
from pathlib import Path

from . import oslock

ROOT = Path(__file__).resolve().parents[2]
# in this order: the short names are written from the command tree
FILES = ("fieldkit/core/cmdtree.json", "fieldkit/desk/aliases_generated.yaml", "fieldkit/desk/platform_index.json")
BUSY = "FIELDKIT_GENERATING"
LATER = "FIELDKIT_GENERATE_LATER"       # the start of a job sets it: 274 s of the keeper for one job (2026-12-24, G18.108)


def put(path, text):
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


KEEP = 40                                            # commits whose files are kept, the last USED ones (about 2 MB each)


def _changes_the_build(line):
    """A line of `git status --porcelain`: False only for a file outside fieldkit/ that git does not know. Nothing reads
    such a file here, and a checkout people work in always has one: the main checkout never used its kept files."""
    return not line.startswith("??") or line[2:].strip(' "').startswith("fieldkit/")


def _shelf(root=None):
    """-> the folder that holds the files made for exactly this commit, shared by every worktree of the clone; None when
    the checkout is changed (then only a real build is right) or git cannot say. A new worktree of a job cost 20 to 60 s
    of one core for three files another worktree had already made (2026-12-22)."""
    root = root or ROOT
    code, tree = _git(root, "rev-parse", "HEAD^{tree}")
    clean, changed = _git(root, "status", "--porcelain")
    where, common = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if code or clean or where or len(tree) != 1 or any(map(_changes_the_build, changed)) or not common:
        return None
    return Path(common[0]) / "fieldkit-generated" / f"{tree[0]}-py{sys.version_info[0]}.{sys.version_info[1]}"


def _take(shelf, root=None):
    """Copy the kept files here. -> the paths written, or None when the shelf has not all of them."""
    try:
        texts = {rel: (shelf / Path(rel).name).read_text(encoding="utf-8") for rel in FILES}
    except (OSError, ValueError):
        return None
    if not all(texts.values()):
        return None
    with contextlib.suppress(OSError):          # used now: main's files, taken by every new job, are the last to go
        os.utime(shelf)
    return [rel for rel, text in texts.items() if put((root or ROOT) / rel, text)]


def _keep(shelf, root=None):
    """Keep what was just made, and only the KEEP commits used last. A full or read-only disk costs nothing but the copy.
    2026-12-24: eight were kept by the time they were made; every push makes one, so main's own files were gone after
    three minutes and each new job folder made them again, 214 s on a busy disk."""
    import shutil
    with contextlib.suppress(OSError):
        for rel in FILES:
            put(shelf / Path(rel).name, ((root or ROOT) / rel).read_text(encoding="utf-8"))
        old = sorted((x for x in shelf.parent.iterdir() if x.is_dir()), key=lambda x: x.stat().st_mtime, reverse=True)
        for x in old[KEEP:]:
            shutil.rmtree(x, ignore_errors=True)
            with contextlib.suppress(OSError):
                Path(f"{x}.oslock").unlink()


def build_here(missing_only=False, fresh=False):
    """Write this checkout's generated files: copied when this very commit was built before, else made here. -> the paths
    written. With LATER set nothing is made: the caller has a process of its own that makes them right after."""
    shelf = _shelf()
    if shelf and not fresh:
        done = _take(shelf)
        if done is None and os.environ.get(LATER):
            return []
        done = _build_alone(shelf, missing_only) if done is None else done
        if done is not None:
            return done
    done = _make_here(missing_only)
    if shelf:
        _keep(shelf)
    return done


def _build_alone(shelf, missing_only):
    """Two push gates (cmdtree, registry) ask at once: one builds under the shelf's lock, the other waits and takes its
    copy (8 to 9 s each, 18 s side by side, G18.96). -> the paths, or None when the lock cannot be had."""
    try:
        with oslock.held(str(shelf) + ".oslock", 300, 0.1):
            done = _take(shelf)
            if done is None:
                done = _make_here(missing_only)
                _keep(shelf)
            return done
    except (TimeoutError, OSError):
        return None


def _make_here(missing_only=False):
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
                changed = put(path, text)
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
    try:
        r = run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60, moving=True)
    except FileNotFoundError:       # no git on this computer (the double-click installer never asks for it): the files
        return 127, []              # are made here; without this the first start had no commands at all (v0.12.0)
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
    ap.add_argument("--fresh", action="store_true", help="build: make them again, never copy the ones kept for this commit")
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
    done = build_here(a.missing, a.fresh)
    print("built: " + (", ".join(done) or "all current"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
