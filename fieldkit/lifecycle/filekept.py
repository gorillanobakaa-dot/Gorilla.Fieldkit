"""What a round worked out from a few files, kept until one of them changes.

2026-12-30: a quiet keeper round read the same cookbooks, the same 12,400 job lines and the same git settings again every
five minutes, about 1 of its 5 own processor seconds on a slow clock. The answer is kept on disk beside the size and the
time of every file it came from; one changed, new or missing file and the question is asked again.
"""
import hashlib
import json
import os
import time
from pathlib import Path

SETTLED_NS = 2 * 10 ** 9    # a file written this short a time ago can change again with the same size and time


def path():
    from ..core import settings
    return Path(settings.state_root()) / "state" / "keeper" / "file-answers.json"


def _key(files, beside=()):
    """-> one short mark for the size and time of every file and what is read `beside` them; "" when a file was written
    just now. A folder counts by its own time, which moves when a file in it comes or goes."""
    said, newest = [], 0
    for f in files:
        try:
            st = os.stat(f)
            said.append([str(f), st.st_size, st.st_mtime_ns])
            newest = max(newest, st.st_mtime_ns)
        except OSError:
            continue                    # not there: the mark changes when it comes
    if newest > time.time_ns() - SETTLED_NS:
        return ""
    return hashlib.sha256(json.dumps([said, sorted(beside)]).encode()).hexdigest()


def _load():
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _save(d):
    from ..core import heldfile
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    heldfile.replace(tmp, p, reopen=False)


def ask(what, files, read, beside=()):
    """-> `read()`, or what it said while every one of `files` was as it is now. The files are looked at BEFORE the
    question. None is "not known": never kept. Outside a keeper round every question is asked.
    `beside`: what the answer takes from a file that is written in every round (2026-12-31: with the kept list of pull
    requests among its files, one check was worked out again in each round and its kept answer never used)."""
    from . import slotfill
    key = _key(files, beside) if slotfill.in_round() else ""
    if not key:
        return read()
    hit = _load().get(what)
    if isinstance(hit, dict) and hit.get("key") == key:
        return hit.get("said")
    got = read()
    if got is not None:
        try:
            _save({**_load(), what: {"key": key, "said": got}})
        except OSError:                 # a full disk or a held file: the next round asks again
            pass
    return got
