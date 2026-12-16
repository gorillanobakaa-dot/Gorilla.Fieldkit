"""G15.42 record before send: every GitHub write of the ship harness (PR create, tag, release create) writes `begin`
to a journal before the call and `done` after it. When a begin has no done (a timeout or a crash), the next run reads
GitHub first (`lookup`) and adopts what is there; it never sends twice."""
import json
import os
import time
from pathlib import Path


def journal_path(repo="."):
    return Path(os.environ.get("FIELDKIT_SHIP_JOURNAL") or Path(repo) / "state" / "ship-journal.jsonl")


def _add(path, **row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(row, t=time.strftime("%Y-%m-%dT%H:%M:%S")), sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


def pending(path, op, key):
    """True when the newest line for (op, key) is a begin with nothing after it."""
    last = None
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("op") == op and r.get("key") == key:
                last = r.get("phase")
    except OSError:
        return False
    return last == "begin"


def guarded(path, op, key, lookup, send):
    """-> ("adopted", lookup result) when an unfinished earlier send already landed on GitHub, else ("sent", send
    result). The begin line is on disk before send runs. A send that returns a failure leaves `failed` (not pending:
    GitHub refused it, a retry is safe); a crash or timeout leaves the begin pending, so GitHub is read next time."""
    path = Path(path)
    if pending(path, op, key):
        found = lookup()
        if found:
            _add(path, op=op, key=key, phase="done", how="adopted")
            return "adopted", found
    _add(path, op=op, key=key, phase="begin")
    val = send()
    ok = bool(val[0]) if isinstance(val, tuple) else getattr(val, "returncode", 0) == 0
    _add(path, op=op, key=key, phase="done" if ok else "failed")
    return "sent", val
