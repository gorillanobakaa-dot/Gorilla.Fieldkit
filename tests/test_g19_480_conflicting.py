"""G19.480 step 5: the queue status counts finished changes that conflict with main and the age of the oldest."""
import calendar
import time

from fieldkit.method import batch

NOW = calendar.timegm((2026, 12, 28, 12, 0, 0))


def _pr(n, mergeable, hours_ago, title="x"):
    t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - hours_ago * 3600))
    return {"number": n, "title": title, "headRefName": f"fix/{n}", "mergeable": mergeable, "updatedAt": t}


class _GH:
    def __init__(self, prs):
        self.prs = prs

    def batch_prs(self):
        if self.prs is None:
            raise RuntimeError("gh down")
        return self.prs


def test_counts_conflicting_and_oldest_age_and_alarms_over_an_hour():
    c = batch.conflicting(_GH([_pr(1, "CONFLICTING", 6), _pr(2, "CONFLICTING", 0.5), _pr(3, "MERGEABLE", 9)]), now=NOW)
    assert c == {"count": 2, "oldest_min": 360}
    assert batch.conflict_lines(c)[0].startswith("ALARM: 2 finished change(s)")


def test_under_an_hour_is_no_alarm_and_none_is_silent():
    c = batch.conflicting(_GH([_pr(1, "CONFLICTING", 0.5)]), now=NOW)
    assert c["oldest_min"] == 30
    assert not batch.conflict_lines(c)[0].startswith("ALARM")
    assert batch.conflict_lines(batch.conflicting(_GH([]), now=NOW)) == []


def test_unreadable_list_is_none_not_zero():
    assert batch.conflicting(_GH(None), now=NOW) is None
