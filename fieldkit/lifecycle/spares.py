# Version: 1.0.0 · 2026-12-23
"""Job folders made ahead of the job (G18.107).

A job starts in its own copy of the repository. Writing its 5,300 files took 38 s on this laptop, and the one program
that starts every job stood still meanwhile (2026-12-23: a start cost 33 to 164 s, 55 % of the job places were used).
A folder that is already there is renamed and moved to the newest main in 2.4 s.

    take(main, path, base)   one spare becomes `path` at `base`; False when there is none: the caller makes the folder
    give_back(main, path)    a folder whose short work is over becomes a spare again; False: the caller removes it
    stock_later(repo)        after a start: a detached program at low priority makes the spares up again
    python -m fieldkit.lifecycle.spares REPO     that program

A spare is `wt-spare-ID` in the scratch root with `wt-spare-ID.ready` beside it, written last: a folder without that
file is unfinished and is finished by the next run. Renaming the file is the claim, so two starts never get one folder.
"""
import functools
import os
import subprocess
import sys
import time
from pathlib import Path

from . import worktrees
from .. import proc as fkproc
from ..core import generated, oslock, procs

PREFIX, READY = "wt-spare-", ".ready"
TRIES = 2       # git failed once on a busy Windows runner and the next test of the same second passed (2026-12-24, 01:09)


def take(main, path, base, root, run=fkproc.run, env=None):
    for mark in sorted(root.glob(f"{PREFIX}*{READY}")):
        mine = mark.with_suffix(f".{os.getpid()}")
        try:
            if mark.read_text(encoding="utf-8") != str(main):
                continue                                 # a spare of another project
            os.rename(mark, mine)
        except OSError:
            continue                                     # another start took it
        if worktrees._git(main, "worktree", "move", str(mark.with_suffix("")), str(path), run=run)[0]:
            os.rename(mine, mark)                        # a program still has a file open in it: it stays a spare
            continue
        mine.unlink()
        rc, out = worktrees._git(path, "checkout", "--quiet", "--detach", base, run=run, env=env)
        if rc:
            raise worktrees.Refused(f"the folder made ahead did not move to {base}: {out[:200]}")
        return True
    return False


def give_back(main, path, root, run=fkproc.run, want=None):
    """G19.132: the keeper's plan change wrote 6,619 files, changed one line and deleted them all: 20 of the 71 CPU-seconds
    of one send, ten sends in two hours. Its folder is cleaned (compiled and generated files stay) and waits for the next user; with
    enough spares there already, or at any refusal, the caller removes it as before."""
    if len(_ready(main, root)) >= (want or wanted()):
        return False
    d = root / f"{PREFIX}{time.time_ns():x}"
    mine = root / f"{d.name}.{os.getpid()}"
    kept = [x for f in ("__pycache__", "*.pyc", *generated.FILES) for x in ("-e", f)]
    for how in (("checkout", "--quiet", "--force", "--detach"), ("clean", "-ffdxq", *kept)):
        if worktrees._git(path, *how, run=run, env=_later())[0]:
            return False
    mine.write_text(str(main), encoding="utf-8")         # claimed first: the stock run leaves it alone while it moves
    if worktrees._git(main, "worktree", "move", str(path), str(d), run=run)[0]:
        mine.unlink()
        return False
    os.rename(mine, d.with_name(d.name + READY))
    return True


def _later():
    """The checkout hook neither compiles nor generates: nobody works in the folder yet, or any more."""
    return dict(os.environ, FIELDKIT_COMPILE_LATER="1", FIELDKIT_GENERATE_LATER="1")


class Shelf:
    """The spares of one repository, for a short piece of work that needs a folder and gives it back. Never raises: a
    shelf that cannot help says False and the caller makes or removes the folder itself."""

    def __init__(self, repo, root=None, run=fkproc.run):
        self.repo, self.root, self.run = repo, Path(root or worktrees.scratch_root()), run

    @functools.cached_property
    def main(self):
        """The checkout the spares belong to, asked once and only when a folder is wanted."""
        return worktrees.top(self.repo, run=self.run)

    def take(self, path, base="origin/main"):
        try:
            return self.main is not None and take(self.main, path, base, self.root, run=self.run, env=_later())
        except (OSError, worktrees.Refused) as e:
            print(f"no spare folder: {e}", file=sys.stderr)
            return False

    def back(self, path):
        try:
            return self.main is not None and Path(path).is_dir() and give_back(self.main, path, self.root, run=self.run)
        except OSError as e:
            print(f"the folder does not go back: {e}", file=sys.stderr)
            return False


def _ready(main, root):
    return [m for m in root.glob(f"{PREFIX}*{READY}") if m.read_text(encoding="utf-8") == str(main)]


def wanted():
    """Half of the job places this computer carries now, at least one: a small, full or hot laptop keeps one."""
    from . import routing
    d = routing.load()
    return max(1, routing.places(d, routing.choice(d)["mode"])[0] // 2)


def stock(repo, want=None, root=None, run=fkproc.run):
    """-> how many spares were made. One run at a time; a second one ends at once."""
    root = Path(root or worktrees.scratch_root())
    main, made, missed = worktrees.top(repo, run=run), 0, 0
    lock = oslock.FileLock(root / f"{PREFIX}stock.lock")
    if main is None or not lock.take():
        return 0
    try:
        _tidy(root)
        for d in _unfinished(main, root, run):
            made += _finish(main, d, run, "reset", "--quiet", "--hard", "origin/main")
        while missed < TRIES and len(_ready(main, root)) < (want or wanted()):
            d = root / f"{PREFIX}{time.time_ns():x}"
            ok = _finish(main, d, run)
            made, missed = made + ok, missed + (not ok)
    finally:
        lock.release()
    return made


def _unfinished(main, root, run):
    """The folders of this project whose maker was cut off before it could say ready."""
    return [d for d in sorted(root.glob(f"{PREFIX}*")) if d.is_dir() and not list(root.glob(f"{d.name}.*"))
            and worktrees.top(d, run=run) == main]


def _tidy(root):
    """A mark whose folder is gone goes too; a claim whose process is gone is a spare again."""
    from ..method.ci_wake import pid_alive
    for mark in root.glob(f"{PREFIX}*.*"):
        there, claim = mark.with_suffix("").is_dir(), mark.suffix[1:]
        if mark.suffix == READY and not there or claim.isdigit() and not there and not pid_alive(claim):
            mark.unlink()
        elif claim.isdigit() and not pid_alive(claim):
            os.rename(mark, mark.with_suffix(READY))


def _finish(main, d, run, *how):
    """Fill the folder, compile it, then say it is ready. -> True when it is."""
    where, how = (d, how) if how else (main, ("worktree", "add", "--quiet", "--detach", str(d), "origin/main"))
    rc, out = worktrees._git(where, *how, run=run, env=dict(os.environ, FIELDKIT_COMPILE_LATER="1"))
    if rc:
        print(f"spare {d.name}: git {how[0]} ended {rc}: {out[:300]}", file=sys.stderr)
        return False
    if (d / "fieldkit" / "compileonce.py").is_file():
        run([sys.executable, "-m", "fieldkit.compileonce", "build", "--root", str(d)], capture_output=True)
    d.with_name(d.name + READY).write_text(str(main), encoding="utf-8")
    return True


def stock_later(repo):
    """The next start's folder, made while nobody waits; nothing for a job that runs in place (repo None). Never raises:
    without a spare a start only takes longer."""
    if repo is None:
        return None
    try:
        kw = {"creationflags": fkproc.BACKGROUND} if os.name == "nt" else {"start_new_session": True}
        pid = fkproc.Popen([sys.executable, "-m", "fieldkit.lifecycle.spares", str(repo)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=str(worktrees.REPO), **kw).pid
    except OSError:
        return None
    procs.record(pid, "spare-folder", "a job folder made ahead, started by task start (G18.107)")
    return pid


if __name__ == "__main__":
    from ..core import lowprio
    lowprio.lower()
    print(stock(sys.argv[1]))
