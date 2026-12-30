"""W8: a PR that changes only plan text is admitted while main is red; one .py file in the diff is not."""
from fieldkit.method import planonly, train


def test_plan_paths_only():
    assert planonly.is_plan_only(["docs/plan/rows/W8.md", "docs/HARNESS-PLAN.md"])
    assert not planonly.is_plan_only(["docs/plan/rows/W8.md", "fieldkit/method/train.py"])
    assert not planonly.is_plan_only([".github/workflows/tests.yml"])
    assert not planonly.is_plan_only([])


def test_only_test_checks_may_stay_red():
    assert planonly.red_is_skippable(["test (windows-latest)", "shard (ubuntu-latest, 1)"])
    assert not planonly.red_is_skippable(["coverage", "test (windows-latest)"])
    assert not planonly.red_is_skippable([])


class StubGH:
    slug = "x/y"

    def __init__(self, files, failed):
        self._files, self._failed = files, failed

    def files(self, n):
        return self._files

    def failed_checks(self, head):
        return self._failed


def test_red_main_admits_plan_only_but_not_a_py_file():
    plan = StubGH(["docs/plan/rows/W8.md"], ["test (windows-latest)"])
    code = StubGH(["docs/plan/rows/W8.md", "fieldkit/x.py"], ["test (windows-latest)"])
    gate = StubGH(["docs/plan/rows/W8.md"], ["coverage"])
    assert train._plan_only_red(plan, 1, "abc")
    assert not train._plan_only_red(code, 1, "abc")
    assert not train._plan_only_red(gate, 1, "abc")


class RequiredGH(StubGH):
    """A plan-only pull request whose red check the base branch requires (batch PR 4381, 2026-12-29 10:51)."""

    def __init__(self, files, failed, required):
        super().__init__(files, failed)
        self._required = required

    def required_checks(self, base="main"):
        return self._required

    def failed_log(self, head):
        return ["FAILED tests/test_command_sweep_1.py::test_x[shard2] - AssertionError"]

    def pr(self, n):
        return {"headRefOid": "abc", "headRefName": "night/batch-1", "state": "OPEN", "baseRefName": "main"}

    def check_runs(self, sha):
        return [{"name": c, "status": "completed", "conclusion": "failure"} for c in self._failed]


def test_g19_547_a_plan_only_red_on_a_required_check_is_not_called_green():
    need = {"test (ubuntu-latest)", "test (windows-latest)"}
    red = RequiredGH(["docs/plan/rows/W8.md"], ["test (ubuntu-latest)", "shard (ubuntu-latest, 4)"], need)
    got = train._plan_only_state(red, "abc", {"baseRefName": "main"})
    assert got["state"] == "unproven" and "test (ubuntu-latest)" in got["why"] and got["log"]
    assert "shard" not in got["why"].split("red check")[1].split("before")[0], "only the required check is named"
    free = RequiredGH(["docs/plan/rows/W8.md"], ["shard (ubuntu-latest, 4)"], need)
    assert train._plan_only_state(free, "abc", {"baseRefName": "main"}) == {"state": "green", "why": train.PLAN_GREEN}
    old = StubGH(["docs/plan/rows/W8.md"], ["test (windows-latest)"])            # GitHub's list unread: W8 as before
    assert train._plan_only_state(old, "abc", {})["state"] == "green"


def test_g19_547_the_wait_ends_unproven_so_the_train_reruns_the_failed_jobs(monkeypatch):
    red = RequiredGH(["docs/plan/rows/W8.md"], ["test (ubuntu-latest)"], {"test (ubuntu-latest)"})
    monkeypatch.setattr(train, "wait_green", lambda *a, **k: ("red", "CI failed"))
    monkeypatch.setattr(train.strikes, "parked_for", lambda branch: None)
    monkeypatch.setattr(train.strikes, "infra", lambda log: "")
    got = train.ci_wait(red, 7, max_wait_s=1, sleep=lambda s: None)
    assert got["ok"] is False and got["state"] == "unproven" and got["log"], got
    assert "re-run the failed jobs" in got["next"]
    from fieldkit.method import batch
    assert got["state"] in batch.NOBODYS, "the merge train re-runs a red it calls nobody's"
