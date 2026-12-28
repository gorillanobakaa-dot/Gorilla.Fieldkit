"""A finished change that conflicts with main is brought up to date by a program, before any model job (G19.480).

2026-12-27 23:39: nine finished changes stood as conflicting with main, the oldest for hours. GitHub starts no tests
on a head that conflicts, so the merge train never took them. Two of the nine needed no thinking at all:
`fieldkit ship update` joined main in seconds and `fieldkit ship push --auto` sent them. Nobody ran it, and each one
had been given a paid job instead. This module runs those two commands in a scratch work folder of its own.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from .. import proc as fkproc
from . import worktrees


def _folder(repo, branch, head, git):
    """-> (the scratch work folder standing on `branch` at `head`, "") or (None, why not). A local branch of that name
    with other commits is somebody's unsent work: it is left alone."""
    rc, local = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    if rc == 0 and local != head:
        return None, "this computer holds other commits under that branch name"
    path = worktrees.scratch_root() / f"join-{re.sub(r'[^A-Za-z0-9.]+', '-', branch)[:60]}-{head[:8]}"
    made = git(repo, "worktree", "add", str(path), branch) if rc == 0 else git(repo, "worktree", "add", "-b", branch, str(path), head)
    return (path, "") if made[0] == 0 else (None, f"no work folder: {made[1][-160:]}")


def _send(repo, path, run):
    """`fieldkit ship push --auto` on the folder, with the code that runs now. -> (ok, the last line it said)."""
    r = run([sys.executable, "-m", "fieldkit", "ship", "push", "--auto", "--repo", str(path)], cwd=str(repo),
            capture_output=True, text=True, encoding="utf-8", errors="replace")
    said = [ln for ln in ((r.stdout or "") + (r.stderr or "")).splitlines() if ln.strip()]
    return r.returncode == 0, (said[-1] if said else "")[:200]


def join(repo, pr, git=worktrees._git, run=fkproc.run, update=None):
    """Bring the branch of `pr` up to date with main and send it, with no model. -> (ok, plain words).
    Not ok means nothing was sent: the conflict is real (or a gate refused) and a repair job is the next step. The
    scratch folder goes away again either way; the merge commit, when there is one, is on GitHub by then."""
    if update is None:
        from ..method import mergeproof
        update = mergeproof.update
    branch, head = pr["headRefName"], pr["headRefOid"]
    git(repo, "fetch", "--quiet", "origin")
    rc, there = git(repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}")
    if rc != 0 or there != head:
        return False, "its branch has moved since: the next round reads it again"
    path, why = _folder(repo, branch, head, git)
    if not path:
        return False, why
    try:
        d = update(repo=str(path))
        if not d.get("ok") or d.get("state") != "merged":
            return False, f"main does not join by itself ({d.get('state')}): {str(d.get('error') or d.get('next') or '')[:160]}"
        ok, said = _send(repo, path, run)
        return ok, (f"main joined and sent ({d.get('proof', '')}): {said}" if ok else f"main joined, the send was refused: {said}")
    finally:
        git(repo, "worktree", "remove", "--force", str(path))


def main(argv=None):
    """`python -m fieldkit.lifecycle.conflictjoin NUMBER BRANCH HEAD`: one pull request, by hand."""
    n, branch, head = (sys.argv[1:] if argv is None else argv)[:3]
    ok, said = join(Path.cwd(), {"number": int(n), "headRefName": branch, "headRefOid": head})
    print(f"{'JOINED' if ok else 'NOT JOINED'} pull request {n} ({branch}): {said}")
    return 0 if ok else 3


if __name__ == "__main__":
    raise SystemExit(main())
