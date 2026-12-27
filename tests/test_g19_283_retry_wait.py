"""G19.283: a memory wait backs off and says so, the governor wait grows, a stall check names unknown."""
import json

from fieldkit.autopilot import goal, job


def test_g19_283_a_memory_wait_backs_off_and_says_so(monkeypatch):
    assert [job.refused_retry_s(n) for n in range(5)] == [600, 1200, 2400, 2400, 2400]
    seen = []
    monkeypatch.setattr(job.ck, "load", lambda d: json.loads(json.dumps(seen[-1])) if seen else {})
    monkeypatch.setattr(job.ck, "save", lambda d, cp: seen.append(cp))
    r1 = job._queue_refused("d", "free 100 MB, needs 900 MB", now=lambda: 0)
    r2 = job._queue_refused("d", "free 100 MB, needs 900 MB", now=lambda: 0)
    assert r1["why"].startswith("waits for memory (retry in 10 min)")
    assert r2["checkpoint"]["paused_until"] == 1200


def test_g19_283_the_governor_wait_grows_and_a_bare_state_is_unknown():
    assert [goal.governor_wait_s(n) for n in (0, 1, 2, 5)] == [60, 120, 240, 600]
    assert goal.stall_state({}, {})[0] == "unknown"
    st = {"criteria": {}, "jobs": {}, "rounds": 0}
    assert goal.stall_state({}, st) == ("no-stall", "")
