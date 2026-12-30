# Version: 1.0.0 · updated 26-11-03
"""The open-PR guard and the ci-wait wake (owner, 2026-11-03).

    A session that ends its turn while a pull request it worked on is still OPEN, with no `fieldkit ship ci-wait` running
    for that PR, FAILS the end-of-turn check (`fieldkit rotate endcheck --transcript PATH`, exit 3): it must start the
    wait in the background first, or say why the PR is not its to wait for.
    `fieldkit ship ci-wait PR` writes a marker while it runs (its pid and the session that started it) and, when CI
    ends, leaves a wake line for THAT session. The room hook (rotate.hook_line) hands the wake to the session at its
    next prompt or tool call, so the session is woken by the finish, not by a poll.

A wait that ENDS "unproven" (red not proven this branch's) leaves state/ci-waits/handed/pr-N.json: the PR is handed to
ci-wait's verdict, not open work of the session, and the end-of-turn check passes it (I-16: the session looped every
turn). A wait that ends GREEN on a PR the merge train takes (result["train"]) leaves the same record (G19.131: no
wait can run for it, the wait ends at once). A new wait for the PR removes it; a closed or merged PR is skipped by check.

Files: state/ci-waits/pr-N.json (the marker, removed at the end), state/ci-waits/handed/pr-N.json and
state/ci-waits/wake/SESSION.txt (the wake lines).
Writes nothing else; never calls GitHub itself (the caller passes the PR state in).
"""
import json
import os
import subprocess
from fieldkit import proc as fkproc
import time
from pathlib import Path

from ..core.settings import state_root as _state_root


def waits_dir():
    d = Path(os.environ.get("FIELDKIT_CIWAIT_DIR") or (_state_root(Path(__file__).resolve().parents[2]) / "state" / "ci-waits"))
    return d


def _safe(session):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(session or "?"))[:80]


def pid_alive(pid):
    """True when the process exists. Unknown is False: the guard then fails closed."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    try:
        import psutil
        return psutil.pid_exists(pid)
    except ImportError:
        pass
    if os.name == "nt":                                   # os.kill(pid, 0) is Ctrl+C on Windows: never used there
        try:
            r = fkproc.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                           timeout=15)  # waiter: a list that does not come is "unknown", nothing is stopped
            return f'","{pid}","' in r.stdout            # the whole PID column: 12 is not alive because 1234 is
        except (OSError, subprocess.SubprocessError):
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def begin(pr, session, pid=None, now=None):
    """The marker for a running wait: this process, for this PR, started by this session."""
    d = waits_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "handed" / f"pr-{int(pr)}.json").unlink(missing_ok=True)
    (d / f"pr-{int(pr)}.json").write_text(json.dumps({
        "pr": int(pr), "pid": int(pid or os.getpid()), "session": str(session or "?"),
        "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() if now is None else now))}),
        encoding="utf-8")


def _hand_over(pr, session, result, state):
    """G19.131: an unproven red, or a green the merge train takes (no wait can run for it): the verdict has the PR."""
    if state == "UNPROVEN" or (result.get("ok") and result.get("train")):
        (waits_dir() / "handed").mkdir(parents=True, exist_ok=True)
        (waits_dir() / "handed" / f"pr-{int(pr)}.json").write_text(
            json.dumps({"pr": int(pr), "session": str(session or "?"), "head": str(result.get("head") or "")}),
            encoding="utf-8")


def end(pr, session, result, now=None):
    """The wait is over: remove the marker and leave the wake line for the session that started it."""
    (waits_dir() / f"pr-{int(pr)}.json").unlink(missing_ok=True)
    wake = waits_dir() / "wake"
    wake.mkdir(parents=True, exist_ok=True)
    state = str(result.get("state") or "?").upper()
    _hand_over(pr, session, result, state)
    why = " ".join(str(result.get("why") or "").split())[:300]
    nxt = " ".join(str(result.get("next") or "").split())[:300]
    line = f"CI #{int(pr)} finished: {state}" + (f" - {why}" if why else "") + (f". NEXT: {nxt}" if nxt else "")
    with open(wake / f"{_safe(session)}.txt", "a", encoding="utf-8") as f:
        f.write(line.replace("\n", " ") + "\n")
    return line


def take(session):
    """-> the wake lines for this session, read once (the file is removed)."""
    f = waits_dir() / "wake" / f"{_safe(session)}.txt"
    try:
        lines = [x for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
        f.unlink()
    except OSError:
        return []
    return lines


def running(pr, session=None, alive=pid_alive):
    """True when a ci-wait for this PR is running (its marker's process is alive)."""
    try:
        m = json.loads((waits_dir() / f"pr-{int(pr)}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(alive(m.get("pid"))) and not (alive is pid_alive and number_reused(m))


BORN_SLACK_S = 5


def number_reused(m, born=None):
    """The marker's process number now belongs to a program started AFTER the marker was written: the wait is gone
    and the system gave its number away (G19.499 step 5, the same look as batchwatch.another_program). Unread: False."""
    try:
        from ..core import proc as coreproc
        b = (born or coreproc.create_time)(int(m.get("pid")))
        at = time.mktime(time.strptime(str(m.get("started")), "%Y-%m-%d %H:%M:%S"))
    except (OSError, ValueError, TypeError):
        return False
    return b is not None and b > at + BORN_SLACK_S


def check(sessions_prs, state_fn, session=None, alive=pid_alive):
    """-> [reason] for each OPEN PR the session mentioned with no ci-wait running. [] when the turn may end.
    state_fn(url) -> OPEN / MERGED / CLOSED / None (None = unknown: it counts as open, the guard fails closed)."""
    fails = []
    for url in sessions_prs:
        st = state_fn(url)
        if st in ("MERGED", "CLOSED"):
            continue
        num = url.rstrip("/").rsplit("/", 1)[-1]
        if not num.isdigit():
            continue
        if running(num, session, alive) or (waits_dir() / "handed" / f"pr-{num}.json").is_file():
            continue
        fails.append(f"{url} is {st or 'not checked'} and no `fieldkit ship ci-wait {num}` is running for it: start it "
                     f"in the background (it wakes this session when CI ends), or say why this session does not wait")
    return fails


UNREAD_S = 3600          # a result nobody took for this long has no live reader: one finding (G19.271). Only a finding: nothing is ended


def _still_open(num, state_fn):
    """A finished pull request owes nobody its CI result; an unknown state counts as open."""
    return (state_fn(num) if state_fn else None) in (None, "OPEN")


def _unread_wakes(now, min_age_s, state_fn):
    out = []
    for f in sorted((waits_dir() / "wake").glob("*.txt")):
        try:
            if now - f.stat().st_mtime < min_age_s:
                continue
            lines = f.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        nums = [(ln, ln.split("#", 1)[-1].split(" ", 1)[0]) for ln in lines]
        out += [(int(n), f"{ln.strip()} - nobody reads it: the session that waited has not taken the line")
                for ln, n in nums if n.isdigit() and _still_open(int(n), state_fn)]
    return out


def _unread_handed(now, min_age_s, state_fn):
    out = []
    for f in sorted((waits_dir() / "handed").glob("pr-*.json")):
        try:
            num = int(f.stem.split("-", 1)[1])
            young = now - f.stat().st_mtime < min_age_s
        except (OSError, ValueError):
            continue
        if not young and _still_open(num, state_fn):
            out.append((num, f"CI ended for pull request {num}, handed to the verdict, still open and nobody waits"))
    return out


def orphans(now=None, min_age_s=UNREAD_S, state_fn=None):
    """-> [(pr, text)]: CI results with no reader, of pull requests still OPEN (state_fn(num); unknown counts as open).
    (1) a wake line the session never took for min_age_s; (2) a PR handed to the verdict (handed/pr-N.json) older than
    min_age_s. Reads only. The keeper's pass turns each into a finding (report)."""
    now = time.time() if now is None else now
    return _unread_wakes(now, min_age_s, state_fn) + _unread_handed(now, min_age_s, state_fn)


def report(found, add=None):
    """Register each orphan result once as a roadblock finding (`fieldkit gh findings`); the same PR is the same row."""
    from ..github import findings
    add = add or findings.add_roadblock
    for pr, text in found:
        add(f"CI result for pull request {pr} has no reader", text, 0.0, "github")
    return len(found)
