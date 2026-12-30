"""Which GitHub repository a folder belongs to, read from its git files without starting git (G19.132).

`gh` starts git twice at every call only to learn this (`git remote -v`, `git config --get-regexp`), and on Windows each
of those is two programs. A `gh` child started through fieldkit.proc is told with GH_REPO instead. Only a plain case is
answered: one remote, an https address on github.com, nothing chosen with `gh repo set-default`, no included or rewritten address.
Anything else, and every `gh` command that works on the local branch, is left to gh.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# noun -> verbs whose answer does not depend on the local checkout; NAMED ones only with a number, branch or address
VERBS = {"pr": {"list", "view", "edit", "comment", "merge", "ready", "close", "diff", "checks"},
         "run": {"list", "view", "rerun", "cancel", "watch", "download"},
         "issue": {"list", "view", "edit", "comment", "close"},
         "label": {"list"}, "workflow": {"list", "view", "run"}}
NAMED = VERBS["pr"] - {"list"}
LOCAL = ("-R", "--repo", "-d", "--delete-branch", "--hostname")
_SECTION = re.compile(r"^\s*\[\s*([\w.-]+)", re.M)
_REMOTE = re.compile(r'^\s*\[remote "[^"\n]+"\]\s*$(.*?)(?=^\s*\[|\Z)', re.M | re.S)
_URL = re.compile(r"^\s*url\s*=\s*(\S+)\s*$", re.M)
_GITHUB = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?")


def _far(noun, verb, what) -> bool:
    """`gh noun verb what` reads or changes GitHub only; a `pr` verb with no `what` means the local branch."""
    if verb not in VERBS.get(noun, ()):
        return False
    return noun != "pr" or verb not in NAMED or what[:1] not in ("", "-")


def asks(argv) -> bool:
    """True for a `gh` command that needs the repository and nothing else of the folder it runs in."""
    a = [str(x) for x in argv[1:]]
    if any(x in LOCAL or x.startswith(("--repo=", "-R=")) for x in a):
        return False
    noun, verb, what = (a + ["", "", ""])[:3]
    return noun == "api" or _far(noun, verb, what)


def _config(folder):
    """-> the text of the git config of the checkout `folder` is in ('' when there is none); a work folder has its
    main checkout's."""
    here = Path(folder or ".").resolve()
    dot = next((d / ".git" for d in (here, *here.parents) if (d / ".git").exists()), None)
    if dot is None:
        return ""
    if dot.is_file():
        dot = dot.parent / dot.read_text(encoding="utf-8").partition("gitdir:")[2].strip()
        common = dot / "commondir"
        dot = dot / common.read_text(encoding="utf-8").strip() if common.is_file() else dot
    return (dot / "config").read_text(encoding="utf-8")


def of_folder(folder=None) -> str:
    """-> "owner/name", or '' when the folder's own files do not say it beyond doubt."""
    try:
        text = _config(folder)
    except (OSError, UnicodeDecodeError):
        return ""
    names = {s.lower() for s in _SECTION.findall(text)}
    urls = [u for body in _REMOTE.findall(text) for u in _URL.findall(body)]
    if len(urls) != 1 or names & {"include", "includeif", "url"} or "gh-resolved" in text:
        return ""
    m = _GITHUB.fullmatch(urls[0])
    return f"{m[1]}/{m[2]}" if m else ""


def told(kw: dict, argv) -> dict:
    """kw of a `gh` child with GH_REPO set, when the command only needs the repository and nobody chose one."""
    env = kw.get("env") if kw.get("env") is not None else os.environ
    if env.get("GH_REPO") or env.get("GH_HOST") or env.get("GIT_DIR") or not asks(argv):
        return kw
    slug = of_folder(kw.get("cwd"))
    return {**kw, "env": {**env, "GH_REPO": slug}} if slug else kw
