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
import re
from datetime import datetime
from pathlib import Path

from ..core import contain
from ..lifecycle import onewalk
from ..lifecycle.onewalk import HOLDS

MAX_BYTES = 16 * 1024
OLD_S = 24 * 3600
SLACK_S = 120


def _files(root, now=None):
    """-> the files that can be a hold or a switch. Names only: nothing is opened here."""
    return [Path(root, n) for _, n in onewalk.names(root, now) if not n.endswith(".tmp")]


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
    now = time.time() if now is None else now
    return sorted(x for root in (where if where is not None else roots()) for x in look_at(root, _files(root, now), now, born))


def look_at(root, files, now, born=contain.ctime):
    """-> [(name, why)] for these files below `root`: the daily look reads a part of them in each round (turns.py)."""
    if not contain.psutil:
        return []                                         # no process can be read: nothing is proven
    found = ((f, _why(f, now, born)) for f in files)
    return [(f.relative_to(root).as_posix(), why) for f, why in found if why]
