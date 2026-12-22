"""Is the process of a job still THAT job's process? A PID alone proves nothing: after a restart the same number belongs
to another program (2026-12-22: the ended job T-20261221-235624 looked alive because its PID was now a WebView, so it
held one of four slots; `task stop` on Windows would have closed that WebView). A job records when its process was
born; a process with the same number and another birth is not the job. What cannot be measured stays "alive": a slow or
unreadable job is never called dead."""
import sys
import time

from ..core import proc as coreproc

LEGACY_LATE_S = 15 * 60    # a record from before `born`: its process started within minutes of the record, never later


def _how():
    # Linux: ticks since boot, so a wrong clock set right by the network never makes a living job look like another one
    return "linux" if sys.platform.startswith("linux") else None


def birth(pid):
    """-> {"create_time", "how"} to keep in the job's record, or None when it cannot be read."""
    how = _how()
    try:
        born = coreproc.create_time(int(pid), how)
    except (TypeError, ValueError):
        return None
    return None if born is None else {"create_time": born, "how": how or coreproc._method()}


def _pid_alive(pid):
    from ..peers.peers import pid_alive
    return pid_alive(pid)


def reused(t, create_time=coreproc.create_time):
    """True only on proof that the live process with this job's PID is another program."""
    try:
        pid = int(t.get("pid") or 0)
    except (TypeError, ValueError):
        return False
    born = t.get("born")
    if pid <= 0:
        return False
    if isinstance(born, dict) and born.get("create_time") is not None and born.get("how"):
        now = create_time(pid, born["how"])
        return now is not None and abs(now - float(born["create_time"])) > coreproc.CT_TOLERANCE
    if t.get("resumed") or not t.get("at"):
        return False
    try:
        at = time.mktime(time.strptime(t["at"], "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return False
    now = create_time(pid, "psutil")
    return now is not None and now > at + LEGACY_LATE_S


def lock_left(path, empty_s=30, pid_alive=None, create_time=coreproc.create_time):
    """Did the holder of this lock file (its PID is the text) end without removing it? Proof only: the process is gone, or
    the number now belongs to a program born after the lock. A holder that is slow keeps it; the waiter gives up by
    itself. A lock with no PID in it (a crash between two lines, an older version) is left behind after `empty_s`."""
    try:
        since = path.stat().st_mtime
        text = path.read_text(encoding="ascii", errors="replace").strip()
    except OSError:
        return False
    if not text.isdigit():
        return time.time() - since > empty_s
    pid = int(text)
    try:
        if not (pid_alive or _pid_alive)(pid):
            return True
        born = create_time(pid, "psutil")
    except (OSError, ValueError):
        return False
    return born is not None and born > since + coreproc.CT_TOLERANCE


def alive(t, pid_alive=None):
    """Does this job's own process run? `pid_alive` (a test's fake) answers alone."""
    if pid_alive is not None:
        return bool(pid_alive(int(t["pid"])))
    return bool(_pid_alive(int(t["pid"]))) and not reused(t)
