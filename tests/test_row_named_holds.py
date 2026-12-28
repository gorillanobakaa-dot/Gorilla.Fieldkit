from fieldkit.lifecycle import keeper


class K:
    parked = staticmethod(lambda name: name.startswith("park/"))
    _ROW_ID = keeper.Ports._ROW_ID
    _rows_held = keeper.Ports._rows_held
    _rows_named = keeper.Ports._rows_named


def test_pr_naming_a_row_holds_it_without_its_file():
    rows = [
        {"number": 3703, "title": "Build the alarm (G19.470)", "headRefName": "fix/a", "files": [], "commits": []},
        {"number": 5, "title": "x", "headRefName": "fix/b", "files": [{"path": "docs/plan/rows/G1.2.md"}],
         "commits": [{"messageHeadline": "G19.471 and G19.4710x"}]},
        {"number": 6, "title": "G9.9", "headRefName": "park/c", "files": [], "commits": []},
    ]
    held = K()._rows_held(rows)
    assert held == {"G19.470": 3703, "G1.2": 5, "G19.471": 5}


def test_the_open_list_never_asks_github_for_commits():
    """2026-12-28 04:06-04:21: `gh pr list --limit 1000 --json ...,files,commits` was refused by GitHub (it counts
    1,000 requests x 100 commits x authors = 1,000,000 nodes, limit 500,000); every row said "GitHub not read" and
    seven of eight job places stood free."""
    asked = []

    class Gh:
        slug = "o/r"

        def _json(self, *a):
            asked.append(a[-1])
            return []

    class Asks(keeper.Ports):
        def __init__(self):
            pass

        def gh(self):
            return Gh()

    assert Asks().row_requests() == {}
    assert asked and all("commits" not in fields.split(",") for fields in asked), asked
