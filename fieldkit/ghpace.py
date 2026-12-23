"""ONE GitHub pace for every process on this computer (P59, owner 2026-12-18).

GitHub's secondary (burst) limit blocked the account while hourly use was tiny: ten jobs each pacing themselves meant
ten times the rate. Every `gh` child started through fieldkit.proc, and every call of analytics.ghclient, waits here
first. A lock file in ONE folder serialises the callers; a stamp file holds the time of the last call. Reads keep
READ_GAP_S apart, writes (pr create/merge, release, POST/PATCH/PUT/DELETE) WRITE_GAP_S apart (GitHub asks for about a
second between content-creating calls). Each call is also appended to calls.jsonl: the measured calls per minute.

When GitHub does refuse one caller for its burst limit, `refused` writes ONE hold that every caller waits through: before,
each process found out by itself, and every new refused call made GitHub's own block longer.

Never kills anything: a lock is taken over only when the PID written in it no longer runs.
FIELDKIT_GH_PACE=off turns it off; FIELDKIT_GH_PACE_DIR moves the folder.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

READ_GAP_S = 0.25
WRITE_GAP_S = 1.5
STALE_S = 30.0
HOLD_S = 60.0                  # GitHub asks for at least a minute; doubled when the next refusal comes soon after
HOLD_MOST_S = 900.0
LOG_MOST = 2_000_000           # bytes of calls.jsonl; the log grew 2 MB a day without an end
_REFUSED = re.compile(r"secondary rate limit|abuse detection", re.I)
# the `gh` verbs that write, by noun: only a classification for the pace, nothing here runs or publishes anything
_WRITE_VERBS = {
    "pr": {"create", "merge", "edit", "comment", "close", "ready"},
    "release": {"create", "upload", "delete", "edit"},
    "issue": {"create", "comment", "edit", "close"},
    "workflow": {"run"},
    "run": {"rerun", "cancel"},
    "repo": {"create", "delete"},
    "label": {"create"},
    "gist": {"create"},
}


def folder() -> Path:
    return Path(os.environ.get("FIELDKIT_GH_PACE_DIR") or Path.home() / ".fieldkit" / "gh-pace")


def kind(args) -> str:
    """'write' or 'read' for the arguments after `gh`."""
    a = [str(x) for x in args]
    if len(a) >= 2 and a[1] in _WRITE_VERBS.get(a[0], ()):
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


def _hold() -> dict:
    try:
        h = json.loads((folder() / "hold.json").read_text(encoding="utf-8"))
        return {"until": float(h["until"]), "secs": float(h["secs"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"until": 0.0, "secs": 0.0}


def hold_left(clock=time.time) -> float:
    """Seconds every caller still waits after a refusal; 0 when there is none or the pace is off."""
    if os.environ.get("FIELDKIT_GH_PACE", "").lower() == "off":
        return 0.0
    return min(HOLD_MOST_S, max(0.0, _hold()["until"] - clock()))        # a clock set back never makes it longer


def refused(text, retry_after=None, clock=time.time) -> bool:
    """GitHub's answer names the burst limit -> one hold for every process. A hold that runs already is kept: the calls
    that were under way when it began are refused too and say nothing new."""
    if not _REFUSED.search(text or ""):
        return False
    now, old = clock(), _hold()
    if old["until"] <= now:
        again = now - old["until"] < HOLD_MOST_S
        secs = float(retry_after) if str(retry_after or "").isdigit() else old["secs"] * 2 if again else HOLD_S
        secs = min(HOLD_MOST_S, max(HOLD_S, secs))
        try:
            folder().mkdir(parents=True, exist_ok=True)
            (folder() / "hold.json").write_text(json.dumps({"until": now + secs, "secs": secs}), encoding="utf-8")
        except OSError:
            pass
    return True


def _holder_gone(path: Path, clock) -> bool:
    """Proof the lock's holder is gone: its PID no longer runs. A lock with no PID yet (the holder died between create
    and write) is taken over only after STALE_S; a held lock with a live PID never is."""
    try:
        pid = int(path.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        pid = 0
    if pid <= 0:
        return clock() - path.stat().st_mtime > STALE_S
    from fieldkit.peers.peers import pid_alive
    return not pid_alive(pid)


def _lock(d: Path, clock, sleep):
    path = d / "pace.lock"
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return path
        except FileExistsError:
            try:
                if _holder_gone(path, clock):
                    path.unlink()
                    continue
            except OSError:
                continue
            sleep(0.02)
        except OSError:
            sleep(0.05)


def _trim(log: Path) -> None:
    """Keep the newer half of the call log, whole lines only. In place: a reader that has the file open stops nothing,
    and any failure leaves it for the next call."""
    try:
        if log.stat().st_size <= LOG_MOST:
            return
        with open(log, "r+b") as f:
            f.seek(-(LOG_MOST // 2), os.SEEK_END)
            tail = f.read().split(b"\n", 1)[-1]
            f.seek(0)
            f.truncate()
            f.write(tail)
    except OSError:
        pass


def wait(what: str = "read", clock=time.time, sleep=time.sleep, most=None) -> float:
    """Block until this caller may call GitHub; -> seconds waited. Never raises. `most`: the caller's own limit in
    seconds; a hold that outlasts it is waited that long and no longer, then the caller asks as it always did."""
    if os.environ.get("FIELDKIT_GH_PACE", "").lower() == "off":
        return 0.0
    try:
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        t0 = clock()
        while (left := hold_left(clock)) > 0:
            room = left if most is None else min(left, most - (clock() - t0))
            if room <= 0:
                break
            sleep(min(room, 5.0))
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
            log = d / "calls.jsonl"
            _trim(log)
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": round(now, 3), "kind": what, "pid": os.getpid()}) + "\n")
        finally:
            try:
                lock.unlink()
            except OSError:
                pass
        return max(0.0, clock() - t0)
    except Exception as e:  # noqa: BLE001 - never raises, but says so in the log
        _unpaced(e)
        return 0.0


def _unpaced(err) -> None:
    """One line in calls.jsonl (kind unpaced): per_minute and the sitrep then show a broken pace."""
    try:
        with open(folder() / "calls.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time(), 3), "kind": "unpaced", "pid": os.getpid(),
                                "error": str(err)[:200]}) + "\n")
    except OSError:
        pass


def per_minute(since_s: float = 3600, clock=time.time) -> dict:
    """Measured calls per minute from the shared log: {peak, mean, calls, writes}."""
    try:
        lines = (folder() / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {"peak": 0, "mean": 0.0, "calls": 0, "writes": 0, "unpaced": 0}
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
            "writes": sum(1 for r in rows if r["kind"] == "write"),
            "unpaced": sum(1 for r in rows if r["kind"] == "unpaced")}
