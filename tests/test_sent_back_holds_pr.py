"""G19.156: a job the reviewer sent back leaves its pull request not final; the merge queue then leaves it."""
from fieldkit import refusals
from fieldkit.lifecycle import tasks
from fieldkit.method import train


class Gh:
    repo = "."

    def __init__(self):
        self.comments, self.left = [], []

    def pr(self, n):
        return {"headRefName": "fix/x", "headRefOid": "a" * 40, "state": "OPEN", "isDraft": False,
                "labels": [{"name": train.LABEL}]}

    def comment(self, n, body):
        self.comments.append(body)
        return True, ""

    def leave(self, n):
        self.left.append(n)


def test_a_green_declared_pr_of_a_sent_back_job_is_left_by_the_queue():
    gh = Gh()
    why = tasks.hold_pr({"pr": "https://github.com/o/r/pull/77", "verdict_why": "half done"}, gh)
    assert why == "sent back by its reviewer: half done" and gh.left == [77]
    ok, _, line = train.readiness(gh.pr(77), train.parse_markers(gh.comments))
    assert not ok and line == "pending: sent back by its reviewer: half done"


def test_no_pr_no_hold():
    assert tasks.hold_pr({"pr": ""}, Gh()) == ""


def test_refusals_of_one_job_newest_first(tmp_path):
    job = "T-20261225-202626-e3df5e"
    for i in range(3):
        refusals.record("guard", f"refused {i}", root=tmp_path, job=job)
    refusals.record("guard", "other job", root=tmp_path, job="T-20261225-000000-aaaaaa")
    rows = refusals.of_job(job, root=tmp_path)
    assert [r["text"] for r in rows] == ["refused 2", "refused 1", "refused 0"]


def test_close_holds_the_pr_when_it_records_a_send_back(monkeypatch):
    held = []
    monkeypatch.setattr(tasks, "hold_pr", lambda rec, gh=None: held.append(rec))
    monkeypatch.setattr(tasks, "_append", lambda rec: None)
    t = {"id": "T-x", "accept": "true"}
    tasks._close(t, "done", "n", "https://github.com/o/r/pull/9", "local",
                 lambda *a: {"kind": "send_back", "why": "half done"})
    assert held and held[0]["pr"].endswith("/pull/9") and held[0]["verdict_why"] == "half done"
