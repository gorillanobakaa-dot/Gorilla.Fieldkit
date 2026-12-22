"""G15.15: `ship ci-wait --main` waits for main's own run; a run GitHub's queue replaced is followed, never a result."""
from fieldkit.method import train


def run(i, sha, status="completed", conclusion="success"):
    return {"databaseId": i, "headSha": sha, "status": status, "conclusion": conclusion if status == "completed" else ""}


def test_a_green_run_of_the_commit_is_green():
    assert train.main_cover([run(2, "b"), run(1, "a")], "a") == ("green", run(1, "a"))


def test_a_replaced_run_is_followed_to_the_newer_run_that_contains_it():
    runs = [run(3, "c", conclusion="failure"), run(2, "b", conclusion="cancelled"), run(1, "a", conclusion="cancelled")]
    state, r = train.main_cover(runs, "a")
    assert (state, r["databaseId"]) == ("red", 3)


def test_a_cancelled_run_is_never_green():
    assert train.main_cover([run(1, "a", conclusion="cancelled")], "a")[0] == "pending"


def test_a_running_newer_run_keeps_waiting():
    runs = [run(2, "b", status="in_progress"), run(1, "a", conclusion="cancelled")]
    assert train.main_cover(runs, "a")[0] == "pending"


def test_a_commit_not_listed_yet_keeps_waiting():
    assert train.main_cover([run(1, "a")], "z") == ("pending", None)


def test_the_newest_run_of_a_commit_wins():
    runs = [run(2, "a"), run(1, "a", conclusion="failure")]
    assert train.main_cover(runs, "a")[1]["databaseId"] == 2


class _Gh:
    slug = "o/r"

    def __init__(self, pages, head="a", run_meta=None):
        self.pages, self.head, self.run_meta, self.calls = list(pages), head, run_meta or {}, 0

    def base_head(self, base="main"):
        return self.head

    def _json(self, *args):
        if args[0] == "api":
            return self.run_meta
        self.calls += 1
        return self.pages.pop(0) if len(self.pages) > 1 else self.pages[0]

    def failed_log(self, sha, lines=30):
        return [f"FAILED tests/test_x.py::t ({sha})"]


def test_wait_main_waits_through_the_queue_then_reports_green():
    slept = []
    gh = _Gh([[run(1, "a", status="queued")], [run(2, "b", status="in_progress"), run(1, "a", conclusion="cancelled")],
              [run(2, "b"), run(1, "a", conclusion="cancelled")]])
    r = train.wait_main(gh, max_wait_s=600, sleep=slept.append, clock=lambda: 0)
    assert r["ok"] and r["state"] == "green" and r["run"] == 2 and "replaced" in r["why"] and len(slept) == 2


def test_wait_main_red_carries_the_failed_log():
    r = train.wait_main(_Gh([[run(1, "a", conclusion="failure")]]), sleep=lambda s: None, clock=lambda: 0)
    assert not r["ok"] and r["state"] == "red" and r["log"] == ["FAILED tests/test_x.py::t (a)"]


def test_wait_main_gives_up_as_pending_and_cancels_nothing():
    t = iter(range(0, 10_000, 100))
    r = train.wait_main(_Gh([[run(1, "a", status="queued")]]), max_wait_s=250, sleep=lambda s: None, clock=lambda: next(t))
    assert r["state"] == "pending" and not r["ok"] and "again" in r["next"]


def test_a_push_run_on_main_is_read_as_main():
    gh = _Gh([[]], run_meta={"event": "push", "head_branch": "main", "head_sha": "abc"})
    assert train.run_on_main(gh, 49376615584) == "abc"
    gh = _Gh([[]], run_meta={"event": "pull_request", "head_branch": "fix/x", "head_sha": "abc"})
    assert train.run_on_main(gh, 49376615584) == ""


def test_a_short_sha_finds_its_run():
    """G15.15 (2026-12-14): `ci-wait --main --sha d4c6a0c0` said pending for an hour; the runs carry the full sha."""
    full = "d4c6a0c0" + "1" * 32
    assert train.main_cover([run(2, "e" * 40), run(1, full)], "D4C6A0C0") == ("green", run(1, full))
    assert train.main_cover([run(1, full)], "d4c6")[0] == "pending"          # too short to name one commit
    assert not train._same_commit(full, "")


def wrun(i, sha, wf, **k):
    return dict(run(i, sha, **k), workflowName=wf)


def test_every_workflow_of_the_repository_counts_not_a_guessed_tests_yml():
    runs = [wrun(2, "a", "release-inputs", conclusion="failure"), wrun(1, "a", "CI")]
    assert train.main_cover_all(runs, "a")[0] == "red"
    assert train.main_cover_all([wrun(1, "a", "CI"), wrun(2, "a", "x", status="queued")], "a")[0] == "pending"
    assert train.main_cover_all([wrun(1, "a", "ci")], "a")[0] == "green"
    quick, full = wrun(1, "a", "plain messages"), wrun(2, "a", "tests")
    assert train.main_cover_all([quick, full], "a") == ("green", full)      # the answer names the run that decided


def test_wait_main_never_asks_for_a_named_workflow():
    seen = []

    class G(_Gh):
        def _json(self, *a):
            seen.append(a)
            return super()._json(*a)
    r = train.wait_main(G([[wrun(1, "a", "ci")]]), sleep=lambda s: None, clock=lambda: 0)
    assert r["state"] == "green" and "--workflow" not in seen[0]
