"""G19.11: a preflight refusal queues the job (paused-resumable, paused_until set), it never fails it."""
from fieldkit.autopilot import budget as bud
from fieldkit.autopilot import checkpoint as ck
from fieldkit.autopilot import job


def test_refused_queues_not_fails(tmp_path):
    r = job._queue_refused(tmp_path, "free RAM 100 MB under floor", now=lambda: 1000.0)
    assert r["status"] == "paused-resumable" and r["rc"] == bud.EXIT_PAUSED
    cp = ck.load(tmp_path)
    assert cp["paused_until"] == 1600.0 and cp["status"] == "paused-resumable"
    assert "waits for memory" in r["why"] and "under floor" in r["why"]
