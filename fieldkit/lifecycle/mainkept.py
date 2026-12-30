"""What git said about one commit of main, kept from round to round until main moves.

The text of a file, the list of rows and the commits that name a row are fixed for one commit. 2026-12-30: with nothing
new on main the keeper still started seven programs in every round to read the same words again, about 2.5 of the 12
processor seconds of a quiet round on a slow clock. The file holds the answers for ONE commit: another commit empties it.
"""
import json
import os
from pathlib import Path

MOST = 200          # answers kept for one commit; a quiet round needs about ten. not measured: only a bound for the file


def path():
    from ..core import settings
    return Path(settings.state_root()) / "state" / "keeper" / "main-answers.json"


def _load(repo, sha):
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    same = isinstance(d, dict) and d.get("repo") == str(repo) and d.get("sha") == sha
    return d if same and isinstance(d.get("said"), dict) else {"repo": str(repo), "sha": sha, "said": {}}


def _save(d):
    from ..core import heldfile
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    heldfile.replace(tmp, p, reopen=False)


def ask(repo, what, read):
    """-> `read()`, or what it said before for the commit origin/main is on now. None is "not known": never kept. The
    commit is read BEFORE the question, from git's own files; when they do not say, or outside a keeper round, every
    question is asked."""
    from ..core import installed
    from . import slotfill
    sha = installed.commit_of(repo, "refs/remotes/origin/main") if slotfill.in_round() else None
    if not sha:
        return read()
    key = ("main-answers", str(repo), sha)
    d = slotfill.round_kept(key) or slotfill.round_keep(key, _load(repo, sha))
    if what not in d["said"]:
        got = read()
        if got is None or len(d["said"]) >= MOST:
            return got
        d["said"][what] = got
        try:
            _save(d)
        except OSError:                 # a full disk or a held file: the next round asks again
            pass
    return d["said"][what]
