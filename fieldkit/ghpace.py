"""ONE GitHub pace for every process on this computer (P59, owner 2026-12-18).

GitHub's secondary (burst) limit blocked the account while hourly use was tiny: ten jobs each pacing themselves meant
ten times the rate. Every `gh` child started through fieldkit.proc, and every call of analytics.ghclient, waits here
first. A lock file in ONE folder serialises the callers; a stamp file holds the time of the last call. Reads keep
READ_GAP_S apart, writes (pr create/merge, release, POST/PATCH/PUT/DELETE) WRITE_GAP_S apart (GitHub asks for about a
second between content-creating calls). Each call is also appended to calls.jsonl: the measured calls per minute.

Never kills anything: a lock older than STALE_S (a holder holds it for the gap only) is taken over, nothing else.
FIELDKIT_GH_PACE=off turns it off; FIELDKIT_GH_PACE_DIR moves the folder.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

READ_GAP_S = 0.25
WRITE_GAP_S = 1.5
STALE_S = 30.0
_WRITE_WORDS = {("pr", "create"), ("pr", "merge"), ("pr", "edit"), ("pr", "comment"), ("pr", "close"), ("pr", "ready"),
                ("release", "create"), ("release", "upload"), ("release", "delete"), ("release", "edit"),
                ("issue", "create"), ("issue", "comment"), ("issue", "edit"), ("issue", "close"),
                ("workflow", "run"), ("run", "rerun"), ("run", "cancel"), ("repo", "create"), ("repo", "delete"),
                ("label", "create"), ("gist", "create")}


def folder() -> Path:
    return Path(os.environ.get("FIELDKIT_GH_PACE_DIR") or Path.home() / ".fieldkit" / "gh-pace")


def kind(args) -> str:
    """'write' or 'read' for the arguments after `gh`."""
    a = [str(x) for x in args]
    if len(a) >= 2 and (a[0], a[1]) in _WRITE_WORDS:
        return "write"
    if a and a[0] == "api":
        for i, x in enumerate(a):
            if x in ("-X", "--method") and i + 1 < len(a) and a[i + 1].upper() != "GET":
                return "write"
    return "read"


def is_gh(argv) -> bool:
    if isinstance(argv, (list, tuple)) and argv:
        return Path(str(argv[0])).stem.lower() == "gh"
    return False


def _lock(d: Path, clock, sleep):
    path = d / "pace.lock"
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            return path
        except FileExistsError:
            try:
                if clock() - path.stat().st_mtime > STALE_S:
                    path.unlink()
                    continue
            except OSError:
                continue
            sleep(0.02)
        except OSError:
            sleep(0.05)


def wait(what: str = "read", clock=time.time, sleep=time.sleep) -> float:
    """Block until this caller may call GitHub; -> seconds waited. Never raises."""
    if os.environ.get("FIELDKIT_GH_PACE", "").lower() == "off":
        return 0.0
    try:
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        t0 = clock()
        lock = _lock(d, clock, sleep)
        try:
            stamp = d / "last.json"
            try:
                last = json.loads(stamp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                last = {}
            due = float(last.get("read", 0)) + READ_GAP_S
            if what == "write":
                due = max(due, float(last.get("write", 0)) + WRITE_GAP_S)
            left = due - clock()
            if left > 0:
                sleep(left)
            now = clock()
            last["read"] = now
            if what == "write":
                last["write"] = now
            stamp.write_text(json.dumps(last), encoding="utf-8")
            with open(d / "calls.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": round(now, 3), "kind": what, "pid": os.getpid()}) + "\n")
        finally:
            try:
                lock.unlink()
            except OSError:
                pass
        return max(0.0, clock() - t0)
    except Exception:
        return 0.0


def per_minute(since_s: float = 3600, clock=time.time) -> dict:
    """Measured calls per minute from the shared log: {peak, mean, calls, writes}."""
    try:
        lines = (folder() / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {"peak": 0, "mean": 0.0, "calls": 0, "writes": 0}
    now, rows, buckets = clock(), [], {}
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if now - r["t"] <= since_s:
            rows.append(r)
            m = int(r["t"] // 60)
            buckets[m] = buckets.get(m, 0) + 1
    mins = max(1.0, since_s / 60)
    return {"peak": max(buckets.values(), default=0), "mean": round(len(rows) / mins, 2), "calls": len(rows),
            "writes": sum(1 for r in rows if r["kind"] == "write")}
