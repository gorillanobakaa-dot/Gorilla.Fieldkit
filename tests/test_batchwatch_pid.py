"""G19.499: a process number the system gave to another program is not the merge train's run."""
import json

from fieldkit.method import batchwatch


def _marker(tmp_path, monkeypatch, at=1000, pid=4242):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    (tmp_path / "batch-inflight.json").write_text(json.dumps({"at": at, "pid": pid}), encoding="utf-8")


def test_g19_499_a_number_given_to_a_later_program_is_no_running_batch(monkeypatch, tmp_path):
    _marker(tmp_path, monkeypatch)
    yes = lambda pid: True                                            # noqa: E731 - the number is in use
    assert "batch run pid 4242" in batchwatch.inflight([], 1060, yes, born=lambda pid: 990.0)      # the run itself
    assert batchwatch.inflight([], 1060, yes, born=lambda pid: 1040.0) == ""                       # born after the marker
    assert "batch run pid 4242" in batchwatch.inflight([], 1060, yes, born=lambda pid: 1001.5)     # the marker's own second


def test_g19_499_a_start_time_that_cannot_be_read_never_calls_the_run_gone(monkeypatch, tmp_path):
    _marker(tmp_path, monkeypatch)

    def no_read(pid):
        raise OSError("access denied")
    assert "batch run pid 4242" in batchwatch.inflight([], 1060, lambda pid: True, born=no_read)
    assert "batch run pid 4242" in batchwatch.inflight([], 1060, lambda pid: True, born=lambda pid: None)
