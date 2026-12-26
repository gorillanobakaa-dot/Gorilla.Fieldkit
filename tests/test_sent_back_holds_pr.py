"""G19.156: a job the reviewer sent back leaves its pull request not final; the merge queue then leaves it."""
import pytest

from fieldkit import refusals
from fieldkit.lifecycle import tasks
from fieldkit.method import train


class Gh:
    repo, slug = ".", "o/r"

    def __init__(self, state="OPEN", refuses=""):
        self.comments, self.left, self.state, self.refuses = [], [], state, refuses

    def pr(self, n):
        return {"headRefName": "fix/x", "headRefOid": "a" * 40, "state": self.state, "isDraft": False,
                "labels": [{"name": train.LABEL}]}

    def comment(self, n, body):
        self.comments.append(body)
        return self.refuses != "comment", "refused by GitHub"

    def leave(self, n):
        self.left.append(n)
        return self.refuses != "leave", "refused by GitHub"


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


def close(verdict, pr):
    """The road of a job whose process ended."""
    tasks._close({"id": "T-x", "accept": "true"}, "done", "n", pr, "local", lambda *a: {"kind": verdict, "why": "half done"})


def refuse(verdict, pr):
    """The road of a job that reported by itself."""
    tasks.sent_back({"id": "T-x", "pr": pr, "verdict": verdict, "verdict_why": "half done", "reported": "2026-12-25 10:00:00"}, {})


@pytest.fixture()
def said(monkeypatch):
    """-> run(road, verdict, gh, pr): the room lines that road writes about the pull request."""
    lines, real = [], tasks.hold_pr
    monkeypatch.setattr(tasks, "_append", lambda rec: None)
    monkeypatch.setattr(tasks, "_room", lambda obj, detail: lines.append(f"{obj} {detail}"))

    def run(road, verdict, gh, pr="https://github.com/o/r/pull/9"):
        monkeypatch.setattr(tasks, "hold_pr", lambda rec: real(rec, gh))
        road(verdict, pr)
        return lines
    return run


@pytest.mark.parametrize("road", [close, refuse])
@pytest.mark.parametrize("verdict", ["send_back", "fix_itself"])
def test_both_roads_hold_the_pr_and_say_it(said, road, verdict):
    gh = Gh()
    assert said(road, verdict, gh) == [
        "task:T-x pull request https://github.com/o/r/pull/9 not final: sent back by its reviewer: half done"]
    assert gh.left == [9]


def test_a_report_that_leaves_out_the_pr_holds_the_one_the_job_named_before(monkeypatch):
    held, pr = [], "https://github.com/o/r/pull/9"
    monkeypatch.setattr(tasks, "_append", lambda rec: None)
    monkeypatch.setattr(tasks, "hold_pr", lambda rec: held.append(rec["pr"]))
    tasks._close({"id": "T-x", "accept": "true", "pr": pr}, "done", "n", "", "local", lambda *a: {"kind": "send_back", "why": "x"})
    tasks.sent_back({"id": "T-x", "pr": "", "verdict": "send_back", "reported": "2026-12-25 10:00:00"}, {"pr": pr})
    assert held == [pr, pr]


def test_a_pass_holds_nothing(said):
    gh = Gh()
    assert said(close, "pass", gh) == [] and gh.left == []


@pytest.mark.parametrize("road", [close, refuse])
@pytest.mark.parametrize("gh, why", [
    (Gh(state="MERGED"), "not-open"), (Gh(refuses="comment"), "refused by GitHub"), (Gh(refuses="leave"), "refused by GitHub")])
def test_a_hold_github_did_not_do_is_said_on_both_roads(said, road, gh, why):
    line, = said(road, "send_back", gh)
    assert "NOT held: " in line and why in line


def test_the_same_number_in_another_repository_is_never_held_here():
    gh = Gh()
    assert tasks.hold_pr({"pr": "https://github.com/o/OTHER/pull/8"}, gh) == "NOT held: it is in o/other, not in o/r"
    assert tasks.hold_pr({"pr": "8"}, gh).startswith("NOT held: 8 is no pull request address")
    assert not gh.comments and not gh.left


def test_the_hold_goes_to_the_repository_of_the_address_and_never_to_another_owner(monkeypatch):
    class Own:
        def __init__(self, repo):
            self.slug = "Me/Fieldkit"
    monkeypatch.setattr(train, "GH", Own)
    assert tasks._gh_of("me/browser").slug == "me/browser"
    with pytest.raises(ValueError, match="another owner"):
        tasks._gh_of("stranger/browser")


def test_close_records_the_commit_the_verdict_judged(monkeypatch):
    """G19.161: the ledger line carries the head the hold was written on; a later commit frees the request."""
    wrote = []
    monkeypatch.setattr(tasks, "_hold_if_sent_back", lambda rec: rec.update(verdict_head="aaa111"))
    monkeypatch.setattr(tasks, "_append", wrote.append)
    monkeypatch.setattr(tasks, "stored", lambda tid, note, verdict: {"note": note})
    t = {"id": "T-1", "accept": "x"}
    tasks._close(t, "done", "n", "https://github.com/o/r/pull/9", "s", lambda *a: {"kind": "send_back", "why": "no"})
    assert wrote[0]["verdict_head"] == "aaa111"
