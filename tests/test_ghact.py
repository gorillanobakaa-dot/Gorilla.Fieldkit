"""fk gh rerun / update / close: the tests fail when an action fires without proof (a waiting run re-run, a branch
that is not behind updated, a close with no carrier), when it fires twice for one head, or when it is not logged."""
import json

import pytest

from fieldkit.github import ghact
from fieldkit.github.ghcore import Stop


class Reader:
    """A fake ghcore reader: answers `api PATH` from a dict, counts calls."""

    def __init__(self, answers):
        self.answers, self.calls, self.free = answers, 0, 0

    def json(self, *args):
        self.calls += 1
        path = [a for a in args if a.startswith("repos/")][0]
        for k, v in self.answers.items():
            if path.startswith(k):
                return v, ""
        return None, "HTTP 404: Not Found"


class Actor:
    """A fake ship train actor: records what it was asked to change."""

    def __init__(self, ok=True):
        self.did, self.ok = [], ok

    def rerun_failed(self, sha):
        self.did.append(("rerun_failed", sha))
        return self.ok, [11], "" if self.ok else "refused"

    def update_branch(self, n, head):
        self.did.append(("update_branch", n, head))
        return self.ok, ""

    def comment(self, n, body):
        self.did.append(("comment", n, body))
        return self.ok, ""

    def _gh(self, *args):
        self.did.append(("gh",) + args)
        return (0 if self.ok else 1), "", ""


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path))
    return tmp_path


def pr(n, state="open", head="h1", ms="clean", merged=False):
    return {"state": state, "merged_at": "2026-12-12T00:00:00Z" if merged else None, "head": {"sha": head, "ref": f"b{n}"},
            "mergeable_state": ms, "title": f"change {n}"}


def runs(*items):
    return {"workflow_runs": [{"id": i, "name": n, "status": s, "conclusion": c} for i, n, s, c in items]}


def test_update_refused_for_a_member_of_an_open_batch(monkeypatch):
    """G19.468: a member of a batch still in its tests gets no update; a request outside any batch does."""
    from fieldkit.method import batch
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): [{"kind": "opened", "pr": 50, "members": [5]}])
    a = Actor()
    r = ghact.update(5, "acme/App", gh=Reader({"repos/acme/App/pulls/5": pr(5, ms="behind", head="h5"),
                                               "repos/acme/App/compare/": {"behind_by": 2}}), act=a)
    assert r["result"] == "refused" and "still being tested" in r["why"] and r["next"] == "fk gh pr 50" and not a.did
    r = ghact.update(9, "acme/App", gh=Reader({"repos/acme/App/pulls/9": pr(9, ms="behind", head="h9"),
                                               "repos/acme/App/compare/": {"behind_by": 2}}), act=a)
    assert r["result"] == "done" and a.did == [("update_branch", 9, "h9")]


def test_rerun_refuses_a_waiting_run_it_is_not_a_failure():
    a = Actor()
    r = ghact.rerun(7, "acme/App", gh=Reader({"repos/acme/App/pulls/7": pr(7),
                                              "repos/acme/App/actions/runs": runs((1, "tests", "queued", None))}), act=a)
    assert r["result"] == "refused" and "waiting, not failing" in r["why"] and not a.did


def test_rerun_a_failed_pr_once_per_head_and_log_it(state):
    g = Reader({"repos/acme/App/pulls/7": pr(7), "repos/acme/App/actions/runs": runs((1, "tests", "completed", "failure"))})
    a = Actor()
    assert ghact.rerun(7, "acme/App", gh=g, act=a)["result"] == "done"
    assert a.did == [("rerun_failed", "h1")]
    again = ghact.rerun(7, "acme/App", gh=g, act=a)
    assert again["result"] == "refused" and "already re-run once" in again["why"] and len(a.did) == 1
    rows = [json.loads(x) for x in (state / "actions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["result"] for r in rows] == ["done", "refused"] and rows[0]["why"].startswith("GitHub says tests failure")


def test_rerun_a_run_id_uses_failed_jobs_only():
    a = Actor()
    g = Reader({"repos/acme/App/actions/runs/48000000001": {"head_sha": "h9", "name": "tests", "status": "completed",
                                                             "conclusion": "timed_out"}})
    assert ghact.rerun(48000000001, "acme/App", gh=g, act=a)["result"] == "done"
    assert a.did == [("gh", "run", "rerun", "48000000001", "-R", "acme/App", "--failed")]


def test_update_only_when_behind_and_a_conflict_names_the_local_path():
    a = Actor()
    r = ghact.update(5, "acme/App", gh=Reader({"repos/acme/App/pulls/5": pr(5, ms="clean"),
                                               "repos/acme/App/compare/": {"behind_by": 0}}), act=a)
    assert r["result"] == "refused" and "not behind" in r["why"] and not a.did
    r = ghact.update(5, "acme/App", gh=Reader({"repos/acme/App/pulls/5": pr(5, ms="blocked"),
                                               "repos/acme/App/compare/": {"behind_by": 3}}), act=a)
    assert r["result"] == "done" and "by 3 commit" in r["why"]           # behind, though GitHub says "blocked"
    a.did.clear()
    r = ghact.update(5, "acme/App", gh=Reader({"repos/acme/App/pulls/5": pr(5, ms="dirty")}), act=a)
    assert r["result"] == "refused" and "fieldkit ship update" in r["next"] and not a.did
    r = ghact.update(5, "acme/App", gh=Reader({"repos/acme/App/pulls/5": pr(5, ms="behind", head="h2")}), act=a)
    assert r["result"] == "done" and a.did == [("update_branch", 5, "h2")]
    r = ghact.update(5, "acme/App", gh=Reader({"repos/acme/App/pulls/5": pr(5, ms="behind", head="h2")}), act=a)
    assert r["result"] == "refused" and "already updated once" in r["why"]   # once per head


def test_close_needs_why_and_a_live_or_merged_carrier():
    a = Actor()
    with pytest.raises(Stop):
        ghact.close(5, "acme/App", "", 6, gh=Reader({}), act=a)
    with pytest.raises(Stop):
        ghact.close(5, "acme/App", "dup", 5, gh=Reader({}), act=a)
    g = Reader({"repos/acme/App/pulls/5": pr(5), "repos/acme/App/pulls/6": pr(6, state="closed")})
    r = ghact.close(5, "acme/App", "same change", 6, gh=g, act=a)
    assert r["result"] == "refused" and "carries nothing" in r["why"] and not a.did


def test_close_comments_first_then_closes_and_keeps_the_branch():
    a = Actor()
    g = Reader({"repos/acme/App/pulls/5": pr(5), "repos/acme/App/pulls/6": pr(6, state="closed", merged=True)})
    r = ghact.close(5, "acme/App", "same change", 6, gh=g, act=a)
    assert r["result"] == "done"
    assert a.did[0][0] == "comment" and "carried by #6" in a.did[0][2]
    assert a.did[1] == ("gh", "pr", "close", "5", "-R", "acme/App")
    assert not any("--delete-branch" in x for d in a.did for x in d if isinstance(x, str))


def test_dry_run_changes_nothing():
    a = Actor()
    g = Reader({"repos/acme/App/pulls/7": pr(7), "repos/acme/App/actions/runs": runs((1, "tests", "completed", "failure"))})
    assert ghact.rerun(7, "acme/App", gh=g, act=a, dry=True)["result"] == "dry-run" and not a.did
    r = ghact.update(5, "acme/App", gh=Reader({"repos/acme/App/pulls/5": pr(5, ms="behind")}), act=a, dry=True)
    assert r["result"] == "dry-run" and not a.did


def test_command_refuses_without_a_number(capsys):
    assert ghact.main("rerun", []) == 2
    assert "NEXT:" in capsys.readouterr().out


def main_run(rid, status="queued", head="a1", created="2026-12-13T05:00:00Z", wid=9, event="push", branch="main", conclusion=None):
    return {"id": rid, "status": status, "head_sha": head, "created_at": created, "workflow_id": wid, "event": event,
            "head_branch": branch, "conclusion": conclusion}


def sup(target, newer, ahead="ahead"):
    return Reader({"repos/acme/App/actions/runs/100": target, "repos/acme/App/actions/runs?": {"workflow_runs": newer},
                   "repos/acme/App/compare/": {"status": ahead}})


def test_supersede_cancels_a_queued_main_run_a_newer_run_contains_and_logs_both_ids(state):
    a = Actor()
    g = sup(main_run(100), [main_run(101, "in_progress", "b2", "2026-12-13T06:00:00Z")])
    r = ghact.supersede(100, "acme/App", gh=g, act=a)
    assert r["result"] == "done" and r["superseded_by"] == 101
    assert a.did == [("gh", "run", "cancel", "100", "-R", "acme/App")]
    assert json.loads((state / "actions.jsonl").read_text(encoding="utf-8").splitlines()[0])["superseded_by"] == 101


def test_supersede_never_cancels_a_running_run_or_a_non_main_push():
    a = Actor()
    nw = [main_run(101, "queued", "b2", "2026-12-13T06:00:00Z")]
    assert ghact.supersede(100, "acme/App", gh=sup(main_run(100, "in_progress"), nw), act=a)["result"] == "refused"
    assert ghact.supersede(100, "acme/App", gh=sup(main_run(100, branch="feat"), nw), act=a)["result"] == "refused"
    assert ghact.supersede(100, "acme/App", gh=sup(main_run(100, event="pull_request"), nw), act=a)["result"] == "refused"
    assert not a.did


def test_supersede_needs_a_newer_same_workflow_run_that_contains_the_commit():
    a = Actor()
    later = "2026-12-13T06:00:00Z"
    assert ghact.supersede(100, "acme/App", gh=sup(main_run(100), [main_run(101, "queued", "b2", later, wid=5)]), act=a)["result"] == "refused"
    assert ghact.supersede(100, "acme/App", gh=sup(main_run(100), [main_run(99, "queued", "b2", "2026-12-13T04:00:00Z")]), act=a)["result"] == "refused"
    assert ghact.supersede(100, "acme/App", gh=sup(main_run(100), [main_run(101, "queued", "b2", later)], ahead="diverged"), act=a)["result"] == "refused"
    assert ghact.supersede(100, "acme/App", gh=sup(main_run(100), [main_run(101, "completed", "b2", later, conclusion="failure")]), act=a)["result"] == "refused"
    assert not a.did


def test_a_main_run_with_a_failed_job_is_cancelled_only_on_that_proof():
    """G18.11 (L62): a failed main run keeps ~60 queued jobs ahead of the good run. A running run is cancelled only when
    GitHub reports a failed job in it; a slow run, or one with no failed job, is never touched."""
    nw = [main_run(101, "in_progress", "b2", "2026-12-13T06:00:00Z")]

    def run_with(jobs):
        r = sup(main_run(100, "in_progress"), nw)
        r.answers = {"repos/acme/App/actions/runs/100/jobs": {"jobs": jobs}, **r.answers}
        return r
    a = Actor()
    r = ghact.supersede(100, "acme/App", gh=run_with([{"name": "lint", "conclusion": "failure"}]), act=a)
    assert r["result"] == "done" and "already failed" in r["why"]
    assert a.did == [("gh", "run", "cancel", "100", "-R", "acme/App")]
    b = Actor()
    for jobs in ([], [{"name": "t", "conclusion": None}], [{"name": "t", "conclusion": "success"}]):
        assert ghact.supersede(100, "acme/App", gh=run_with(jobs), act=b)["result"] == "refused"
    assert not b.did


def test_supersede_dry_run_changes_nothing():
    a = Actor()
    g = sup(main_run(100), [main_run(101, "queued", "b2", "2026-12-13T06:00:00Z")])
    assert ghact.supersede(100, "acme/App", gh=g, act=a, dry=True)["result"] == "dry-run" and not a.did


def test_an_empty_request_closes_with_a_reason_alone_and_a_full_one_never():
    a = Actor()
    r = ghact.close(5, "acme/App", "equals main", None, gh=Reader({"repos/acme/App/pulls/5": dict(pr(5), changed_files=0)}), act=a)
    assert r["result"] == "done" and "empty (0 changed files)" in a.did[0][2]
    for facts in (pr(5), dict(pr(5), changed_files=3)):          # not counted, or work inside: nothing is closed
        a = Actor()
        with pytest.raises(Stop):
            ghact.close(5, "acme/App", "equals main", None, gh=Reader({"repos/acme/App/pulls/5": facts}), act=a)
        assert not a.did


def test_done_before_skips_other_heads_and_bad_lines(state):
    (state / "actions.jsonl").write_text(
        json.dumps({"action": "rerun", "repo": "a/b", "head": "h1", "result": "done"}) + "\nnot json h2\n"
        + json.dumps({"action": "rerun", "repo": "a/b", "head": "h2", "result": "refused"}) + "\n", encoding="utf-8")
    assert ghact.done_before("rerun", "a/b", "h1")["head"] == "h1"
    assert ghact.done_before("rerun", "a/b", "h2") is None


def test_done_before_finds_the_newest_match_without_reading_the_whole_log(state, monkeypatch):
    row = {"action": "rerun", "repo": "a/b", "head": "h1", "result": "done"}
    other = json.dumps({**row, "head": "h9"}) + "\n"
    (state / "actions.jsonl").write_text(
        json.dumps({**row, "at": 1}) + "\n" + json.dumps({**row, "at": 2}) + "\n" + other * 5000, encoding="utf-8")

    def whole(*a, **k):
        raise AssertionError("the whole log was read")
    monkeypatch.setattr(type(state), "read_text", whole)
    assert ghact.done_before("rerun", "a/b", "h1")["at"] == 2


def test_supersede_asks_for_one_compare_when_the_newest_run_contains_the_commit(state):
    calls = []
    inner = sup(main_run(100), [main_run(101 + i, "queued", f"b{i}", f"2026-12-13T0{6 + i}:00:00Z") for i in range(3)])

    class Counting:
        def json(self, *a):
            calls.append(a[1])
            return inner.json(*a)
    r = ghact.supersede(100, "acme/App", gh=Counting(), act=Actor())
    assert r["superseded_by"] == 103 and len([c for c in calls if "/compare/" in c]) == 1   # G19.93: was one per older run first


def test_close_dry_run_changes_nothing():
    a = Actor()
    g = Reader({"repos/acme/App/pulls/5": pr(5), "repos/acme/App/pulls/6": pr(6, state="closed", merged=True)})
    r = ghact.close(5, "acme/App", "same change", 6, gh=g, act=a, dry=True)
    assert r["result"] == "dry-run" and not a.did
