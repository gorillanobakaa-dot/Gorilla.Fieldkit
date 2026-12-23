"""G18.25 / finding L30: `task status` asks GitHub about each dead job's PR. The budget stops asking after 20 s in all,
and a PR it did not get to reads as not merged (fail closed), so the status answers in time."""
from fieldkit.lifecycle import tasks


class Clock:
    def __init__(self, step):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def test_the_merged_check_stops_asking_once_the_budget_is_spent():
    asked = []
    one = tasks.budgeted_merged(seconds=20, check=lambda url: asked.append(url) or True, clock=Clock(step=5))
    results = [one(f"u{i}") for i in range(10)]
    assert len(asked) < 10                       # a dead job per PR would have asked all ten: the budget cut it short
    assert results[0] is True and results[-1] is False
    assert asked == [f"u{i}" for i in range(len(asked))]


def test_within_the_budget_every_answer_is_the_real_one():
    one = tasks.budgeted_merged(seconds=20, check=lambda url: url == "merged", clock=Clock(step=0.1))
    assert one("merged") is True and one("open") is False
