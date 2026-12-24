"""G18.122: a lock between processes is held by the operating system, never by a file somebody has to delete."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fieldkit import ghpace
from fieldkit.core import oslock

REPO = str(Path(__file__).resolve().parents[1])


def child(code, *args, **kw):
    env = dict(os.environ, PYTHONPATH=REPO, **kw.pop("env", {}))
    return subprocess.Popen([sys.executable, "-c", code, *args], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


HOLD = """
import sys
from fieldkit.core.oslock import FileLock
k = FileLock(sys.argv[1])
print(k.take(), flush=True)
sys.stdin.readline()
"""


def test_a_live_holder_keeps_it_and_a_dead_one_has_lost_it(tmp_path):
    p = child(HOLD, str(tmp_path / "a"))
    assert p.stdout.readline().strip() == "True"
    old = time.time() - 86400
    os.utime(tmp_path / "a", (old, old))                      # a day old: age says nothing
    mine = oslock.FileLock(tmp_path / "a")
    assert not mine.take()
    with pytest.raises(TimeoutError):
        with oslock.held(tmp_path / "a", 0.1):
            pass
    p.kill()                                                  # it ends without a word
    p.communicate()
    with oslock.held(tmp_path / "a", 20):
        pass


def test_it_is_free_right_after_release_also_for_this_process(tmp_path):
    one, two = oslock.FileLock(tmp_path / "b"), oslock.FileLock(tmp_path / "b")
    assert one.take() and not two.take()
    one.release()
    one.release()                                             # twice does nothing
    assert two.take()
    two.release()
    with pytest.raises(ValueError):
        with oslock.held(tmp_path / "b", 1):
            raise ValueError
    assert one.take()                                         # given back when the block raised
    one.release()


def test_a_lock_that_cannot_be_opened_is_an_error_not_a_long_wait(tmp_path):
    with pytest.raises(OSError):
        oslock.FileLock(tmp_path / "no" / "folder").take()


CALLS = """
import sys
from fieldkit import ghpace
ghpace.READ_GAP_S = 0.01
for _ in range(int(sys.argv[1])):
    ghpace.wait("read")
"""


def test_a_waiter_that_reads_the_lock_file_never_leaves_it_locked(tmp_path):
    """The old lock was a file with the holder's number: one reader at the wrong moment, and Windows refused to delete it.
    The callers here run at the same time as a program that keeps the lock file open."""
    (tmp_path / "pace.oslock").touch()
    with open(tmp_path / "pace.oslock", "rb"):
        ps = [child(CALLS, "15", env={"FIELDKIT_GH_PACE_DIR": str(tmp_path), "FIELDKIT_GH_PACE": "on"}) for _ in range(6)]
        for p in ps:
            p.communicate(timeout=60)                         # the old lock stood here until its holder was killed
    rows = [json.loads(x) for x in (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["kind"] for r in rows] == ["read"] * 90
    t = sorted(r["t"] for r in rows)
    assert min(b - a for a, b in zip(t, t[1:])) >= 0.008      # still one at a time


def test_the_pace_gives_its_lock_back(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_GH_PACE", "on")
    ghpace.wait("read")
    k = oslock.FileLock(tmp_path / "pace.oslock")
    assert k.take()
    k.release()


def test_the_ledger_the_leases_and_the_places_use_the_same_lock(tmp_path, monkeypatch):
    from fieldkit.lifecycle import nextorder, subslots
    from fieldkit.peers import unread_ledger
    monkeypatch.setattr(nextorder, "home", lambda: tmp_path)
    monkeypatch.setattr(subslots, "LOCK_WAIT_S", 0.1)
    for name, lock in ((".leases.oslock", lambda: nextorder._locked(wait_s=0.1)),
                       ("s.oslock", lambda: subslots._lock(tmp_path / "s.oslock")),
                       ("notes.json.oslock", lambda: unread_ledger._Lock(tmp_path / "notes.json"))):
        k = oslock.FileLock(tmp_path / name)
        with lock():
            assert not k.take(), name                         # held while the block runs
        assert k.take(), name                                 # and given back
        if name != "notes.json.oslock":                       # (the ledger waits 10 s)
            with pytest.raises(TimeoutError), lock():
                pass
        k.release()


def test_g17_107_the_pace_lets_go_even_while_something_still_points_at_its_lock(tmp_path, monkeypatch):
    """A lock freed only because its object was thrown away is not given back: whoever keeps the object blocks the rest."""
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_GH_PACE", "on")
    kept, real = [], ghpace._lock
    monkeypatch.setattr(ghpace, "_lock", lambda d, sleep: kept.append(real(d, sleep)) or kept[-1])
    ghpace.wait("read")
    assert kept
    other = oslock.FileLock(tmp_path / "pace.oslock")
    assert other.take()
    other.release()


def test_the_block_that_held_a_lock_gives_it_back_even_when_it_fails(tmp_path):
    with pytest.raises(ValueError), oslock.held(tmp_path / "x.lock", 1) as mine:
        raise ValueError("the work failed")
    other = oslock.FileLock(tmp_path / "x.lock")                    # `mine` still points at the first lock: only release() frees it
    assert mine is not None and other.take()
    other.release()
