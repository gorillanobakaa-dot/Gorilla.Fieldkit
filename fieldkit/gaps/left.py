"""What a program switched on, took or locked, and never let go: found by looking, for every tool at once.

Why (2026-12-24): a build switched a recording on, was killed, and nobody else looked. For 17 hours every command of
every session paid for it. A tool that takes something writes down its PID; this look reads those names once a day
(`fieldkit gaps`, by the keeper) and says which program is gone. It stops, frees and deletes nothing.

Two kinds are read, in the state folder of the checkout and in ~/.fieldkit:
    a hold      a file named *.lock, *.pid, *.hold or *.busy with the PID in it (a number first, or "pid" in JSON)
    a switch    a JSON file near the top that says "on": true, with its owner's PID, or an "until" that has passed
A finding needs proof AND a day: the process is gone (or the number belongs to a program born after the file was
written), and the file has stood for a day, so a hold its next taker frees by itself is not a finding every time.
"""
import json
import os
import re
from datetime import datetime
from pathlib import Path

from ..core import contain

HOLDS = (".lock", ".pid", ".hold", ".busy")
DEPTH = 4                          # folders below a root that are looked into; 90,000 files stand deeper (72 s to read)
SWITCH_DEPTH = 1                   # a switch stands in the tool's own folder
MAX_BYTES = 16 * 1024
OLD_S = 24 * 3600
SLACK_S = 120


def _files(root):
    """-> (depth, path) of the files that can be a hold or a switch. Names only: nothing is opened here."""
    top = len(Path(root).parts)
    for folder, inner, names in os.walk(root):
        depth = len(Path(folder).parts) - top
        if depth >= DEPTH:
            inner.clear()
        for n in names:
            if n.endswith(HOLDS) or (depth <= SWITCH_DEPTH and n.endswith(".json")):
                yield Path(folder, n)


def _read(path):
    """-> (the JSON object or {}, the text, when it was written), or None for a file that is empty, big or unreadable."""
    try:
        st = path.stat()
        if not 0 < st.st_size <= MAX_BYTES:
            return None
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    try:
        d = json.loads(text)
    except ValueError:
        d = {}
    return (d if isinstance(d, dict) else {}), text, st.st_mtime


def _pid(d, text, hold):
    """The PID a hold or a switch names, or None: "pid", an owner that ends in ":PID", or the first word of a hold."""
    m = re.search(r":(\d+)$", str(d.get("owner") or "")) or (re.match(r"\s*(\d+)\b", text) if hold else None)
    pid = d.get("pid") or (m and m[1])
    return int(pid) if str(pid or "").isdigit() and int(pid) > 0 else None


def _over(d, now):
    try:
        return datetime.fromisoformat(str(d.get("until"))).timestamp() < now
    except (ValueError, OSError, OverflowError):
        return False


def _why(path, now, born):
    """-> why nobody holds this file any more, or ""."""
    got = _read(path)
    if got is None or now - got[2] < OLD_S:
        return ""
    d, text, written = got
    hold = path.name.endswith(HOLDS)
    if not hold and d.get("on") is not True:
        return ""
    if not hold and _over(d, now):
        return "its time is over and it still says on"
    pid = _pid(d, text, hold)
    if pid is None:
        return ""
    start = born(pid)
    if start is None:
        return f"the program that took it (PID {pid}) is gone"
    return f"PID {pid} belongs to a program that started later" if start > written + SLACK_S else ""


def roots():
    from ..core import settings
    return [Path(settings.state_root()) / "state", Path.home() / ".fieldkit"]


def look(where=None, now=None, born=contain.ctime):
    """-> [(name, why)]: each hold or switch whose program is gone. `name` is the place below its root, forward slashes."""
    import time
    if not contain.psutil:
        return []                                         # no process can be read: nothing is proven
    now = time.time() if now is None else now
    out = []
    for root in where if where is not None else roots():
        for f in _files(root):
            why = _why(f, now, born)
            if why:
                out.append((f.relative_to(root).as_posix(), why))
    return sorted(out)
