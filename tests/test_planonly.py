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
