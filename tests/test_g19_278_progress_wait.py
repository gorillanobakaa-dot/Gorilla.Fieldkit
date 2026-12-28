"""G19.278: a queued batch run is waited for while checks finish; a run with no progress ends only the waiter."""
from fieldkit.method import batch


class _Gh:
    def __init__(self, counts):
        self.counts = list(counts)

    def finished_checks(self, sha):
        return self.counts.pop(0)


def _waiter(answers):
    it = iter(answers)
    calls = []

    def one():
        calls.append(1)
        return next(it)
    return one, calls


def test_g19_278_a_queued_run_is_waited_for_and_a_hung_job_is_still_caught():
    t = {"state": "timeout", "head": "abc", "ok": False}
    green = {"state": "green", "ok": True}
    one, calls = _waiter([t, t, t, green])
    assert batch.progress_wait(_Gh([1, 3, 5]), 7, ci_wait=one) == green and len(calls) == 4   # progress: goes on
    one, calls = _waiter([t, t, t, green])
    assert batch.progress_wait(_Gh([2, 2]), 7, ci_wait=one)["state"] == "timeout" and len(calls) == 2  # none: gives up
    one, calls = _waiter([t])
    assert batch.progress_wait(_Gh([None]), 7, ci_wait=one)["state"] == "timeout" and len(calls) == 1  # unreadable


def test_g19_484_a_slow_part_is_named_once_in_the_wait(capsys):
    class G(_Gh):
        def slow_parts(self, sha, now):
            return [{"name": "part 2 on Windows", "running_s": 3000, "median_s": 300}]
    res = iter([{"state": "timeout", "head": "h"}] * 2 + [{"state": "green"}])
    batch.progress_wait(G([1, 3, 5]), 7, ci_wait=lambda: next(res))
    err = capsys.readouterr().err
    assert err.count("part 2 on Windows is on a slow machine") == 1 and "a second copy runs" in err
