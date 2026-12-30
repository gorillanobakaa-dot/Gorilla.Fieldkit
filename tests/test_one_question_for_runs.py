"""2026-12-30: a keeper round asked GitHub five times which test runs are under way, once for each state a run can be in:
five programs, 1.6 processor seconds on a slow clock. One list of the newest runs answers it, but only for a head whose
every run is in that list: an older run that was started again must never read as green."""
import pytest

from fieldkit.lifecycle import keeper

URL = "https://github.com/o/r/actions/runs/{}/job/9"


class _Gh:
    slug = "o/r"

    def __init__(self, runs, requests, broken=False):
        self.runs, self.requests, self.broken, self.asked = runs, requests, broken, []

    def _json(self, *a):
        if a[:2] == ("pr", "list"):
            return [{"number": i, "headRefName": f"fix/{i}", "headRefOid": f"h{i}", "statusCheckRollup": [
                {"name": f"test ({x}-latest)", "status": "COMPLETED", "conclusion": "SUCCESS", "detailsUrl": URL.format(100 + i)}
                for x in ("ubuntu", "windows")]} for i in range(self.requests)]
        self.asked.append(a)
        if "--status" in a:
            return [r for r in self.runs if r["status"] == a[a.index("--status") + 1]]
        if self.broken:
            raise RuntimeError("gh down")
        return self.runs[:int(a[a.index("--limit") + 1])]

    def ci_state(self, sha):
        self.asked.append(("alone", sha))
        return "green", "asked alone"


def _run(i, status="completed", at="2026-12-30T20:00:00Z"):
    return {"databaseId": 100 + i, "headSha": f"h{i}", "status": status, "name": "tests", "createdAt": at}


def _ports(monkeypatch, runs, requests=10, **k):
    p, g = keeper.Ports(), _Gh(runs, requests, **k)
    monkeypatch.setattr(p, "gh", lambda: g)
    p.prs()
    return p, g


@pytest.mark.parametrize("requests", [1, 3, 10, 100])
def test_one_question_answers_for_every_request(monkeypatch, requests):
    p, g = _ports(monkeypatch, [_run(i, "queued" if i == 2 else "completed") for i in range(requests)], requests)
    got = [p.ci_state(f"h{i}")[0] for i in range(requests)]
    assert got == ["pending" if i == 2 else "green" for i in range(requests)], "a run under way again is not green"
    assert len(g.asked) == 1, g.asked


def test_a_run_too_old_for_the_list_is_asked_about_the_older_way(monkeypatch):
    p, g = _ports(monkeypatch, [_run(i) for i in range(10) if i != 4] + [_run(4, "in_progress")])
    p.LAST_RUNS = 9                                      # the run of h4 is older than the newest nine
    assert p.ci_state("h1")[0] == "green" and len(g.asked) == 1
    assert p.ci_state("h4")[0] == "pending", "a list without its run proved it green"
    assert len(g.asked) == 6, "the five older questions, once"


def test_a_list_that_failed_proves_nothing(monkeypatch):
    p, g = _ports(monkeypatch, [_run(4, "in_progress")], broken=True)
    assert p.ci_state("h4")[0] == "pending"
    assert p.ci_state("h5")[0] == "green"
    assert len([a for a in g.asked if "--status" not in a]) == 1, "the broken list is not asked again in this round"


def test_a_stuck_run_is_found_in_the_same_list(monkeypatch):
    p, g = _ports(monkeypatch, [_run(1, "in_progress", "2026-12-30T10:00:00Z"), _run(2, "in_progress")])
    now = 1798660800.0                                   # 2026-12-30 20:00 UTC
    assert p.stuck_runs({"number": 1, "headRefOid": "h1"}, after_min=60, now=now) == [101]
    assert p.stuck_runs({"number": 2, "headRefOid": "h2"}, after_min=60, now=now) == []
    assert len(g.asked) == 1, g.asked


def test_a_new_list_of_requests_asks_for_the_runs_again(monkeypatch):
    p, g = _ports(monkeypatch, [_run(i) for i in range(10)])
    p.ci_state("h1")
    p.prs()
    p.ci_state("h1")
    assert len(g.asked) == 2
