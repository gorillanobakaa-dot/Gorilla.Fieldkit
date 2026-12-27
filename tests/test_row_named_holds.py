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
