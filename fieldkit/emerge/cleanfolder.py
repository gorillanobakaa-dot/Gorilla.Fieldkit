"""Release stages run from a clean folder: what git would publish, never nested work folders or untracked folders.

`clutter(src)` names them; `clean_folder(src)` makes a work folder at the same commit under the scratch root;
`outside_tree(src, tail)` says a failure's findings all lie outside the tracked tree (clutter, not the release)."""
import re
import subprocess
from pathlib import Path

from .. import proc as fkproc

_FOUND = re.compile(r"found: (.+?):\d+ ")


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
    """-> names of the nested git work folders and untracked folders inside `src` (empty: a clean folder)."""
    root = Path(src).resolve()
    names = []
    for line in (_git(src, "worktree", "list", "--porcelain") or "").splitlines():
        if line.startswith("worktree "):
            p = Path(line[9:].strip()).resolve()
            if p != root and root in p.parents:
                names.append(p.relative_to(root).as_posix() + "/")
    for line in (_git(src, "status", "--porcelain", "--untracked-files=normal") or "").splitlines():
        if line.startswith("?? ") and line.rstrip().endswith("/"):
            names.append(line[3:].strip().strip('"'))
    return sorted(set(names))


def clean_folder(src, say=print):
    """A work folder at the commit `src` stands on, under the scratch root. -> its path. No question, no model run."""
    from .. import scratch
    d, _m = scratch.new(purpose="release stages from a clean folder", kind="job")
    work = d / "src"
    got = _git(src, "worktree", "add", "--detach", str(work), "HEAD")
    if got is None:
        raise RuntimeError(f"git worktree add failed for {src}: stages run where they stand")
    say(f"release stages run in a clean work folder at the same commit: {work} (the folder you are in holds "
        f"{', '.join(clutter(src)[:3])} and is left as it is)")
    return str(work)


def outside_tree(src, tail):
    """-> the files a failure names when none of them is tracked (clutter, not the release); else []."""
    names = _FOUND.findall(tail or "")
    have = tracked(src)
    if not names or have is None:
        return []
    root = Path(src).resolve()
    rel = []
    for n in names:
        try:
            rel.append(Path(n).resolve().relative_to(root).as_posix())
        except (ValueError, OSError):
            rel.append(n.replace("\\", "/"))
    return [] if any(r in have for r in rel) else sorted(set(rel))[:5]
