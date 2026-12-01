# Version: 1.0.0 · updated 26-12-01-00-00
"""Does the `fk` / `fieldkit` command import the code of this checkout? (`fieldkit doctor`, `doctor --install`).

2026-12-01: after `git switch` in the main checkout, `fk.exe man push` said "no short name 'man'" while
`python -m fieldkit.aliases man push` worked, until `pip install -e . --no-deps` was run again. `python -m` and
`python -c` import from the current folder, so they never show which folder the installed command imports: only the
editable finder in site-packages decides that. So a fresh Python is asked from an empty folder.

Stale = it imports from a folder other than the main checkout, whose commit is neither the main checkout's nor
origin/main's (a separate installed copy that is level, `fieldkit installed`, is fine).
"""
import os
import sys
import tempfile
from pathlib import Path

from fieldkit import proc as fkproc

ROOT = Path(__file__).resolve().parents[2]


def main_checkout(root=ROOT):
    """-> the repository's main checkout for `root` (itself, or the owner of a linked worktree); None without git."""
    git = Path(root) / ".git"
    if git.is_dir():
        return Path(root)
    if not git.is_file():
        return None
    gitdir = Path(git.read_text(encoding="utf-8").partition("gitdir:")[2].strip())    # MAIN/.git/worktrees/NAME
    return gitdir.parents[2] if gitdir.parent.name == "worktrees" else None


def imported_from(run=fkproc.run):
    """-> the folder an installed command imports `fieldkit` from, or None when it is not installed."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    with tempfile.TemporaryDirectory() as empty:
        r = run([sys.executable, "-P", "-c", "import fieldkit; print(fieldkit.__file__)"], cwd=empty, env=env,
                capture_output=True, text=True, timeout=60)
    out = (r.stdout or "").strip()
    return Path(out).parents[1] if r.returncode == 0 and out else None


def _commit(folder, ref, run):
    if not (Path(folder) / ".git").exists():
        return None
    r = run(["git", "-C", str(folder), "rev-parse", "--verify", "--quiet", ref], capture_output=True, text=True,
            timeout=60)
    return (r.stdout or "").strip() or None


def stale(root=ROOT, found=None, run=fkproc.run):
    """-> a doctor row when the installed command runs other, different code; None when it is fine or unknowable."""
    main = main_checkout(root)
    if main is None:
        return None
    used = found or imported_from(run)
    if used is None or os.path.samefile(used, main):
        return None
    theirs = _commit(used, "HEAD", run)
    if theirs and theirs in (_commit(main, "HEAD", run), _commit(main, "refs/remotes/origin/main", run)):
        return None
    return {"kind": "install", "name": "fk-command", "ok": False,
            "detail": f"fk and fieldkit run old or other code from {used}, not {main}",
            "install": f'"{sys.executable}" -m pip install --no-deps -e "{main}"'}


def repair(row=None, main=None, run=fkproc.run):
    """Point the editable install back at the main checkout. -> exit code; one line, and the command when it fails."""
    row = row or stale(run=run)
    if row is None:
        return 0
    main = main or main_checkout()
    r = run([sys.executable, "-m", "pip", "install", "--no-deps", "-q", "-e", str(main)], capture_output=True,
            text=True, timeout=600)
    if r.returncode:
        print(f"fk command: repair FAILED. Copy this:\n  {row['install']}")
        return 1
    print(f"fk command: repaired, it now runs {main}")
    return 0
