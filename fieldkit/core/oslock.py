# Version: 1.0.0 · 2026-12-23
"""A lock between processes that the operating system holds (G18.122).

The lock belongs to an open file. When its process ends, in any way, the system lets go: no process number to read, no
age to judge, nothing to remove. The file itself stays, empty.

Why not a file that is created and deleted: a waiter has to read it to learn whether the holder still lives, and Windows
refuses to delete a file while another program reads it. The lock then stayed until the holder's whole process ended
(2026-12-23: twelve callers of the GitHub pace made 11 calls in 38 s; 3 s was enough).
"""
import contextlib
import sys
import time
from pathlib import Path


class FileLock:
    """take() -> True when this process now holds it, never waits; release() gives it back."""

    def __init__(self, path):
        self.path, self.f = Path(path), None

    def take(self):
        f = open(self.path, "a+b")                    # cannot be opened: the caller's error, not "held"
        try:
            f.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self.f = f
        return True

    def release(self):
        f, self.f = self.f, None
        if f is None:
            return
        with contextlib.suppress(OSError):
            if sys.platform == "win32":                   # Windows lets go of a closed file's lock in its own time
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        f.close()                                         # Linux and macOS: closing lets go


@contextlib.contextmanager
def held(path, wait_s, step=0.02):
    """Hold the lock for the block; TimeoutError when another process still has it after wait_s."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock, end = FileLock(path), time.monotonic() + wait_s
    while not lock.take():
        if time.monotonic() > end:
            raise TimeoutError(f"lock {path} held")
        time.sleep(step)
    try:
        yield lock
    finally:
        lock.release()
