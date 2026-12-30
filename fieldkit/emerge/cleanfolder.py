"""Release stages run from a clean folder: what git would publish, never nested work folders or untracked folders.

`clutter(src)` names them (None when git could not say); `clean_folder(src)` makes a work folder at the same commit
under the scratch root; `outside_tree(src, tail)` says a failure's output names only findings all outside the tracked
tree (clutter, not the release)."""
import re
import subprocess
from pathlib import Path

from .. import proc as fkproc

_FOUND = re.compile(r"found: (.+?):\d+ ")


class CleanFolderError(RuntimeError):
    """A clean work folder could not be made or read: the cause and the next command, for the person."""


def _git(src, *args):
    """-> stdout of git in `src`, or None when git failed (not a repository, git missing)."""
    try:
        r = fkproc.run(["git", "-C", str(src), *args], capture_output=True, text=True, timeout=120)  # waiter: a git read; the repository is untouched if it gives up
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def tracked(src):
    """-> the set of tracked file names (forward slashes, relative), or None when `src` is no repository."""
    out = _git(src, "ls-files", "-z")
    return None if out is None else {n for n in out.split("\0") if n}


def clutter(src):
    """-> names of the nested git work folders and untracked folders inside `src` (empty: a clean folder);
    None when git could not list the worktrees or the status (never read as clean)."""
    root = Path(src).resolve()
    worktrees = _git(src, "worktree", "list", "--porcelain")
    status = _git(src, "status", "--porcelain", "--untracked-files=normal")
    if worktrees is None or status is None:
        return None
    names = []
    for line in worktrees.splitlines():
        if line.startswith("worktree "):
            p = Path(line[9:].strip()).resolve()
            if p != root and root in p.parents:
                names.append(p.relative_to(root).as_posix() + "/")
    for line in status.splitlines():
        if line.startswith("?? ") and line.rstrip().endswith("/"):
            names.append(line[3:].strip().strip('"'))
    return sorted(set(names))


def clean_folder(src, say=print):
    """A work folder at the commit `src` stands on, under the scratch root. -> its path. No question, no model run.
    Raises CleanFolderError with the next command when the folder cannot be made."""
    from .. import scratch
    try:
        d, _m = scratch.new(purpose="release stages from a clean folder", kind="job")
    except scratch.Refused as e:
        raise CleanFolderError(f"no clean work folder: {e}. Nothing was built; free scratch space, then run the "
                               f"release again.") from e
    work = d / "src"
    if _git(src, "worktree", "add", "--detach", str(work), "HEAD") is None:
        raise CleanFolderError(f"no clean work folder: git worktree add failed for {src}. Nothing was built. "
                               f"See git's words with: git -C {src} worktree add --detach {work} HEAD")
    say(f"release stages run in a clean work folder at the same commit: {work} (the folder you are in holds "
        f"{', '.join((clutter(src) or [])[:3])} and is left as it is)")
    return str(work)


def _only_findings(tail):
    """True when every non-blank line of a failure's output is a finding line (never a failed test or an assertion)."""
    lines = [ln.strip() for ln in (tail or "").splitlines() if ln.strip()]
    return bool(lines) and all(ln.startswith(("found: ", "stored check ")) for ln in lines)


def _relative(name, root):
    """The finding's file as a path under `root` (forward slashes), or the name as it was written."""
    try:
        return Path(name).resolve().relative_to(root).as_posix()
    except (ValueError, OSError):
        return name.replace("\\", "/")


def outside_tree(src, tail):
    """-> the files a failure names when its whole output is findings and none of them is tracked (clutter, not the
    release); else []. A line that is not a finding (a failed test, an assertion) makes it a real failure."""
    names = _FOUND.findall(tail or "") if _only_findings(tail) else []
    have = tracked(src) if names else None
    if not names or have is None:
        return []
    root = Path(src).resolve()
    rel = [_relative(n, root) for n in names]
    return [] if any(r in have for r in rel) else sorted(set(rel))[:5]
