"""Does a branch take back what main has just gained? (G18.125, 2026-12-23)

A job edited ten files on an old base, then copied each whole file onto a branch cut from newer main
(`git checkout OTHER -- FILE`). Git sees an ordinary edit: no conflict, green tests, and two repairs of that day were
gone from the branch (PR 2901, PR 2915). This check reads the last changes main made to every file the branch touches.
When the branch has none of the lines such a change put in, and all of the lines it took out, the branch undid it.

A change that is really meant to be undone says so in a commit line: `Takes-back: WHY`.
"""
import re
from pathlib import Path

from .. import proc as fkproc

REASON = re.compile(r"^Takes-back:\s*\S", re.M)
LOOK_BACK = 400        # commits of main read (about two days at 200 a day); a copy older than that conflicts anyway
MIN_LINE = 12          # a shorter line (`else:`, `return x`) is in every version of a file
SKIP = ("docs/plan/rows/", "docs/plan/done/")          # a row's state line moves on; it is judged by `plan rows --check`


def _git(root, *args, run=fkproc.run, **kw):
    r = run(["git", "-C", str(root), *args], capture_output=True, **kw)
    if r.returncode:
        raise RuntimeError(f"git {args[0]}: {(r.stderr or b'').decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout


def _text(root, *args, run=fkproc.run):
    return _git(root, *args, run=run).decode("utf-8", "replace")


def blobs(root, names, run=fkproc.run):
    """`COMMIT:FILE` names -> {name: set of its lines}; one git program for all of them. A name git has not: no lines."""
    out, data, at = {}, _git(root, "cat-file", "--batch", run=run, input="".join(n + "\n" for n in names).encode()), 0
    for name in names:
        end = data.index(b"\n", at)
        head, at = data[at:end].split(), end + 1
        out[name] = set()
        if head[-1] != b"missing":
            size = int(head[-1])
            lines = data[at:at + size].decode("utf-8", "replace").splitlines()
            out[name], at = {x.strip() for x in lines if len(x.strip()) >= MIN_LINE}, at + size + 1
    return out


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
    want = {f"{r}:{f}" for c, f in looks for r in (c, c + "^", base, "HEAD")}
    text = blobs(root, sorted(want), run=run)
    return [(f, c) for c, f in looks
            if undone(text[f"{c}^:{f}"], text[f"{c}:{f}"], text[f"{base}:{f}"], text[f"HEAD:{f}"])]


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
