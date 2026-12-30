"""Does a branch take back what main has just gained? (G18.125, 2026-12-23)

A job edited ten files on an old base, then copied each whole file onto a branch cut from newer main
(`git checkout OTHER -- FILE`). Git sees an ordinary edit: no conflict, green tests, and two repairs of that day were
gone from the branch (PR 2901, PR 2915). This check reads the last changes main made to every file the branch touches.
When the branch has none of the lines such a change put in, and all of the lines it took out, the branch undid it.

A change that is really meant to be undone says so in a commit line: `Takes-back: WHY`.
"""
import contextlib
import re
import subprocess
import tempfile
from pathlib import Path

from .. import proc as fkproc

REASON = re.compile(r"^Takes-back:\s*\S", re.M)
LOOK_BACK = 400        # commits of main read (about two days at 200 a day); a copy older than that conflicts anyway
MIN_LINE = 12          # a shorter line (`else:`, `return x`) is in every version of a file
SKIP = ("docs/plan/rows/", "docs/plan/done/")          # a row's state line moves on; it is judged by `plan rows --check`


def _git(root, *args, run=fkproc.run):
    r = run(["git", "-C", str(root), *args], capture_output=True)
    if r.returncode:
        raise RuntimeError(f"git {args[0]}: {(r.stderr or b'').decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout


def _text(root, *args, run=fkproc.run):
    return _git(root, *args, run=run).decode("utf-8", "replace")


@contextlib.contextmanager
def blobs(root):
    """-> lines(`COMMIT:FILE`): the set of its lines, asked one at a time of one git program. A name git has not: no
    lines. 2026-12-30: every version of every changed file was read at once, 200 MB more for a moment (dont.yaml alone
    is changed several times an hour), too much for a laptop of 2 GB."""
    with tempfile.TemporaryFile() as said, fkproc.Popen(["git", "-C", str(root), "cat-file", "--batch"],
                                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=said) as git:
        def lines(name):
            try:
                git.stdin.write(name.encode() + b"\n")
                git.stdin.flush()
                head = git.stdout.readline().split()
            except OSError:
                head = []
                with contextlib.suppress(OSError):         # the unsent name is still in the pipe: closing it again would raise
                    git.stdin.close()
            if not head:                                   # git ended: its own words, never "no lines" (a silent pass)
                said.seek(0)
                raise RuntimeError(f"git cat-file: {said.read().decode('utf-8', 'replace').strip()[:200]}")
            if head[-1] == b"missing":
                return set()
            text = git.stdout.read(int(head[-1]) + 1).decode("utf-8", "replace")
            return {x for x in map(str.strip, text.splitlines()) if len(x) >= MIN_LINE}
        yield lines


def recent(root, base, files, run=fkproc.run):
    """-> [(commit, file)]: the last changes main made to `files`, newest first."""
    want, out, commit = set(files), [], ""
    log = _text(root, "-c", "core.quotepath=off", "log", "--no-merges", "--name-only", "--format=@%H", "-n", str(LOOK_BACK),
                base, run=run)
    for line in log.splitlines():
        if line.startswith("@"):
            commit = line[1:]
        elif line in want:
            out.append((commit, line))
    return out


def undone(before, after, base, mine):
    """True when `mine` lacks every line the change before -> after put in, and has every line it took out (as far as
    main still stands by the change)."""
    put_in, took_out = (after - before) & base, (before - after) - base
    return bool(put_in and took_out) and not put_in & mine and took_out <= mine


def finding(root, base_ref, run=fkproc.run):
    """-> [(file, commit)]: changes of main that the branch at HEAD undoes."""
    base = _text(root, "merge-base", base_ref, "HEAD", run=run).strip()
    names = _text(root, "-c", "core.quotepath=off", "diff", "--name-only", "--diff-filter=M", base, "HEAD", run=run)
    files = [f for f in names.splitlines() if not f.startswith(SKIP)]
    looks = recent(root, base, files, run=run) if files else []
    if not looks:
        return []
    found = []
    with blobs(root) as lines:
        for f in dict.fromkeys(f for _, f in looks):       # one file at a time: only its own versions are in memory
            now, mine = lines(f"{base}:{f}"), lines(f"HEAD:{f}")
            found += [(f, c) for c, g in looks if g == f and undone(lines(f"{c}^:{f}"), lines(f"{c}:{f}"), now, mine)]
    return found


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    ref = f"origin/{base}"
    if REASON.search(_text(root, "log", f"{ref}..HEAD", "--format=%B", run=run)):
        return None
    found = finding(Path(root), ref, run=run)
    if not found:
        return None
    what = "; ".join(f"{f} undoes {c[:10]}" for f, c in found[:5])
    return (f"this branch puts back lines main has replaced: {what}. An old copy of the file was written over the new one. "
            "Read `git show COMMIT -- FILE`, put main's lines back, commit; if it is meant, add a commit line `Takes-back: WHY`")
