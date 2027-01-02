# Version: 1.0.0 · 2026-12-31
"""The names in the state folder and in ~/.fieldkit that a daily look wants, from ONE walk for all of them.

2026-12-31: two daily looks (what a dead program left held, what it left half written) walked the same 19,500 folders and
165,000 files 21 minutes apart, 23 seconds of a 2010 laptop's processor. Inside a keeper round the names one look found are
kept for the other. A reader opens each file itself, so a file that is gone since is simply not there; and a file younger
than KEEP_S is no finding for either, so a list of that age hides nothing.
"""
import json
import os
import time
from pathlib import Path

HOLDS = (".lock", ".pid", ".hold", ".busy")
DEPTH = 4                          # folders below a root that are looked into; 90,000 files stand deeper (72 s to read)
SWITCH_DEPTH = 1                   # a switch stands in the tool's own folder
FOLDERS_A_ROUND = 4000             # measured 2027-01-02: 1.0 s of a 2010 processor, 2.5 s just after the computer started
KEEP_S = 3600    # 2026-12-31: the youngest file either look counts is this old (heldfile.HALF_OLD_S); the looks came 21 minutes apart


def _folder(folder):
    """-> ([files], [folders]) by name, links and junctions left out; a folder that is gone or closed is empty."""
    files, inner = [], []
    try:
        with os.scandir(folder) as it:
            for e in it:
                if not e.is_dir(follow_symlinks=False):
                    files.append(e.name)
                elif not getattr(e, "is_junction", bool)():       # Python 3.11 has no such question
                    inner.append(e.name)
    except OSError:
        pass
    return files, inner


def walk(root):
    """-> [(folders below `root`, path below `root`)] of the files that can be a hold, a switch or half written."""
    out = []
    _some(root, [("", 0)], out, None)
    return out


def _some(root, todo, out, most):
    """Look into the folders of `todo`, `most` of them at most (None: all). Both lists change. -> how many were read."""
    n_read = 0
    while todo and (most is None or n_read < most):
        n_read += 1
        below, depth = todo.pop()
        files, inner = _folder(os.path.join(root, below))
        out += [(depth, below + n) for n in files
                if n.endswith(HOLDS) or n.endswith(".tmp") or (depth <= SWITCH_DEPTH and n.endswith(".json"))]
        if depth < DEPTH:
            todo += [(f"{below}{n}/", depth + 1) for n in inner]
    return n_read


def path():
    from ..core import settings
    return Path(settings.state_root()) / "state" / "keeper" / "one-walk.json"


def _kept(root, now):
    try:
        d = json.loads(path().read_text(encoding="utf-8"))[str(root)]
        return d["names"] if 0 <= now - d["at"] < KEEP_S else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _keep(root, now, names):
    _put(root, {"at": now, "names": names})


def _begun(root):
    """-> the walk of `root` an earlier round began, or a new one. A folder that is gone since is simply empty."""
    try:
        d = json.loads(path().read_text(encoding="utf-8"))[str(root)]
        return {"todo": list(d["todo"]), "out": list(d["out"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"todo": [["", 0]], "out": []}


def ready(roots, now=None):
    """True when `names` answers for every root without a walk. Inside a keeper round FOLDERS_A_ROUND folders are read at a
    time and the next round goes on (2027-01-02: the whole walk in the first round after the computer started was most of 25
    processor seconds). Outside a round it is always True: a person's own command looks at once."""
    from . import slotfill
    if not slotfill.in_round():
        return True
    now, most = time.time() if now is None else now, FOLDERS_A_ROUND
    for root in roots:
        if _kept(root, now) is not None:
            continue
        w = _begun(root)
        most -= _some(root, w["todo"], w["out"], most)
        if w["todo"]:
            _put(root, w)
            return False
        _keep(root, now, w["out"])
    return True


def _put(root, entry):
    from ..core import heldfile
    p = path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({**(d if isinstance(d, dict) else {}), str(root): entry}), encoding="utf-8")
        heldfile.replace(tmp, p, reopen=False)
    except OSError:                    # a full disk or a held file: the next look walks itself
        pass


def names(root, now=None):
    """-> `walk(root)`; inside a keeper round, what a look found there in the last KEEP_S seconds."""
    from . import slotfill
    if not slotfill.in_round():
        return walk(root)
    now = time.time() if now is None else now
    got = _kept(root, now)
    if got is None:
        got = walk(root)
        _keep(root, now, got)
    return got
