"""G19.285: three texts say what the code does."""
import time

from fieldkit.lifecycle import joblease


def test_g19_285_a_waiter_on_a_silent_lease_is_told_it_is_held():
    now = time.time()
    rec = {"job": "J", "host": "other-computer", "pid": 1, "since": now - 9000, "beat": now - 9000, "heartbeat": now - 9000}
    ok, why = joblease.live(rec, now=now, host="this-computer")
    assert ok and "left held" in why and "silent is not dead" in why
    assert "ONE JOB RUNS ONCE" in joblease.refusal(rec, why)
