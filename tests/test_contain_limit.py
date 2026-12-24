"""A contained program is stopped when it stands still for its limit, never because it is slow (audit 2026-12-24)."""
import sys

from fieldkit.core import childrun, contain
from fieldkit.core.proc import Runner

WORKS = "import time; t = time.time()\nwhile time.time() - t < 6: sum(range(9999))\nprint('done')"
STANDS = "import time; time.sleep(300)"


def ends_at(moves, seconds=100, moving=True, until=1000):
    """The second at which the limit stops a program whose progress is `moves(second)`."""
    now = [0]
    limit = contain._Limit(seconds, moving, clock=lambda: now[0], sample=lambda pid: moves(now[0]))
    for now[0] in range(until):
        if limit.passed(1):
            return now[0]
    return None


def test_the_limit_counts_standing_still():
    assert ends_at(lambda t: t) is None, "it moves: never stopped"
    assert ends_at(lambda t: 7) == 130, "the first look has nothing to compare with, the next comes 30 s later"
    assert ends_at(lambda t: min(t, 200)) == 330, "stopped one whole limit after its last look that moved"
    assert ends_at(lambda t: t, moving=False) == 100, "a plain limit is a wall"
    assert ends_at(lambda t: 7, seconds=None) is None and contain._Limit(None).left() is None


def test_a_slow_program_in_a_container_goes_on_and_one_that_stands_still_is_stopped():
    assert contain.run([sys.executable, "-c", WORKS], deadline_s=2, moving=True).status == "ok"
    assert contain.run([sys.executable, "-c", WORKS], deadline_s=2).status == "timeout"
    assert contain.run([sys.executable, "-c", STANDS], deadline_s=2, moving=True).status == "timeout"


def test_the_guard_the_patch_step_and_the_build_stage_let_a_slow_program_finish(tmp_path, monkeypatch):
    slow = [sys.executable, "-c", WORKS]
    assert contain.wait_inherit(slow, "slow build", 2) == 0
    monkeypatch.setattr(childrun, "DEADLINE_S", 2)
    assert childrun.run(slow, "slow patch").returncode == 0
    r = Runner(tmp_path).run(slow, timeout=2)
    assert r.ok and "done" in r.stdout
