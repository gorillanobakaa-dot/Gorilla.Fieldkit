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


def test_the_newest_verdict_of_the_owning_job_decides():
    led = {"a": {"pr": "https://github.com/o/r/pull/7", "verdict": "send_back", "verdict_why": "x",
                 "reported": "2026-12-25 21:00:00"},
           "b": {"pr": "https://github.com/o/r/pull/8", "verdict": "send_back", "reported": "2026-12-25 20:00:00"},
           "c": {"pr": "https://github.com/o/r/pull/8", "verdict": "pass", "reported": "2026-12-25 21:00:00"}}
    assert tasks.sent_back_prs(led) == {7: {"why": "x", "head": ""}}


def test_a_commit_after_the_verdict_frees_the_request_and_an_unread_head_holds_it():
    """Zero, 2026-12-25: without a way out a change sent back once waited for ever, also after a repair by hand."""
    judged = {"why": "half done", "head": "aaa111"}
    assert "no commit came since: half done" in tasks.held_back(judged, "aaa111")
    assert tasks.held_back(judged, "bbb222") == ""
    assert "was not read" in tasks.held_back({"why": "half done", "head": ""}, "bbb222")
    assert tasks.held_back(None, "bbb222") == ""


def test_close_records_the_commit_the_verdict_judged(monkeypatch):
    wrote = []
    monkeypatch.setattr(tasks, "hold_pr", lambda rec, gh=None: rec.update(verdict_head="aaa111"))
    monkeypatch.setattr(tasks, "_append", wrote.append)
    monkeypatch.setattr(tasks, "stored", lambda tid, note: {"note": note})
    t = {"id": "T-1", "accept": "x"}
    tasks._close(t, "done", "n", "https://github.com/o/r/pull/9", "s", lambda *a: {"kind": "send_back", "why": "no"})
    assert t["verdict_head"] == "aaa111" and wrote[0]["verdict_head"] == "aaa111"
    assert tasks.sent_back_prs({"T-1": t}) == {9: {"why": "no", "head": "aaa111"}}


def test_close_holds_the_pr_when_it_records_a_send_back(monkeypatch):
    held = []
    monkeypatch.setattr(tasks, "hold_pr", lambda rec, gh=None: held.append(rec))
    monkeypatch.setattr(tasks, "_append", lambda rec: None)
    monkeypatch.setattr(tasks, "stored", lambda tid, note: {"note": note})
    t = {"id": "T-1", "accept": "x"}
    tasks._close(t, "done", "n", "https://github.com/o/r/pull/9", "s", lambda *a: {"kind": "send_back", "why": "no"})
    assert held and held[0]["pr"].endswith("/9")
