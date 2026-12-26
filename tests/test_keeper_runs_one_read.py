"""G19.132: the unfinished runs of a pass are ONE `gh run list`, not five (one per status)."""
from fieldkit.lifecycle.keeper import Ports


class _Gh:
    slug = "o/r"

    def __init__(self, runs):
        self.runs, self.calls = runs, []

    def _json(self, *args):
        self.calls.append(args)
        if "--status" in args:
            return [r for r in self.runs if r["status"] == args[args.index("--status") + 1]]
        return self.runs


def _ports(gh, limit=1000):
    p = Ports.__new__(Ports)
    p.gh = lambda: gh
    p.RUNS_MAX = limit
    return p


RUNS = [{"databaseId": 1, "status": "queued"}, {"databaseId": 2, "status": "in_progress"},
        {"databaseId": 3, "status": "completed"}]


def test_one_read_gives_the_unfinished_runs():
    gh = _Gh(RUNS)
    p = _ports(gh)
    assert [r["databaseId"] for r in p.unfinished_runs()] == [1, 2]
    assert [r["databaseId"] for r in p.runs_in_progress()] == [2]
    assert len(gh.calls) == 1 and "--status" not in gh.calls[0]


def test_a_full_list_falls_back_to_the_five_lists():
    gh = _Gh(RUNS)
    p = _ports(gh, limit=3)
    assert [r["databaseId"] for r in p.unfinished_runs()] == [1, 2]
    assert len(gh.calls) == 6          # one full list (cut), then five by status
