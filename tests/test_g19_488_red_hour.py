"""G19.488 step 4: a red pull request with no repair job for an hour is written once as a repair row."""
from fieldkit.lifecycle import keeper

PR = {"number": 7, "headRefOid": "abc", "headRefName": "fix/x"}


def test_a_red_hour_writes_one_row(monkeypatch):
    rows = []
    monkeypatch.setattr(keeper, "write_gap_row", lambda name, state, text: rows.append(name) or True)
    st = {}
    assert keeper._say_red_hour(st, {"now": 1000.0}, PR) is False
    assert rows == [], "young red: no row"
    assert keeper._say_red_hour(st, {"now": 1000.0 + keeper.RED_HOUR_S}, PR) is True
    assert rows == ["G19.488-red-hour-pr7"]
    other = dict(PR, headRefOid="def")
    assert keeper._say_red_hour(st, {"now": 1000.0 + keeper.RED_HOUR_S}, other) is False, "a new head starts the clock again"
