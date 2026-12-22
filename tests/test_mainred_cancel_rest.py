"""G18.11 / finding L62: a main run that already has a failed job keeps ~60 queued jobs in front of the good run.
It is cancelled only on proof (a failed job AND a newer run waiting), and its red is recorded first."""
import pytest

from fieldkit.method import mainred


def row(i, status, sha, conclusion=None):
    return {"databaseId": i, "status": status, "conclusion": conclusion, "headSha": sha, "event": "push"}


def test_only_a_run_with_a_failed_job_and_a_newer_run_waiting_is_named():
    runs = [row(3, "queued", "c"), row(2, "in_progress", "b"), row(1, "completed", "a", "success")]
    assert mainred.rest_to_cancel(runs, {2: ["shard (ubuntu-latest, 3)"]}) == [{"id": 2, "sha": "b", "failed": ["shard (ubuntu-latest, 3)"]}]
    assert mainred.rest_to_cancel(runs, {}) == []                                   # no failed job: never
    assert mainred.rest_to_cancel([row(2, "in_progress", "b")], {2: ["x"]}) == []   # nothing newer waits: leave it
    assert mainred.rest_to_cancel([row(3, "completed", "c", "success"), row(2, "in_progress", "b")], {2: ["x"]}) == []


def test_a_cancelled_run_with_a_recorded_failure_is_still_red():
    runs = [row(3, "completed", "c", "success"), row(2, "completed", "b", "cancelled"), row(1, "completed", "a", "success")]
    runs = [dict(r, url="u") for r in runs]
    assert mainred.judge(runs)["state"] == "green"
    red = mainred.judge(runs[1:], failed_shas={"b"})
    assert red["state"] == "red" and red["first_red"] == "b"                        # the cancel did not hide it
    assert mainred.judge(runs[1:])["state"] == "green"                              # without the record it would


def test_the_failure_is_recorded_before_the_cancel_and_a_failed_record_cancels_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(mainred, "_failed_path", lambda: tmp_path / "f.json")
    runs = [row(3, "queued", "c"), row(2, "in_progress", "b")]

    class GH:
        slug = "o/r"

        def _json(self, *a):
            return {"jobs": [{"name": "shard 1", "conclusion": "failure"}]} if a[0] == "run" and a[1] == "view" else None

    seen = []

    def cancel(run_id):
        seen.append((run_id, "b" in mainred.failed_shas()))      # recorded already at the moment of the cancel
        return True

    assert mainred.cancel_rest(GH(), runs=runs, run=cancel) == [2] and seen == [(2, True)]
    monkeypatch.setattr(mainred, "record_failed", lambda *a, **k: False)
    assert mainred.cancel_rest(GH(), runs=runs, run=cancel) == [] and len(seen) == 1
