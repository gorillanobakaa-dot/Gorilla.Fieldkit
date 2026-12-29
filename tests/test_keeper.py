

def test_g11_45_recovered_line_measures_the_outage_window():
    from fieldkit.lifecycle import keeper
    st = {"gh_blind": {"at": "2026-12-28 14:56:25", "cause": "x"}}
    out = keeper.gh_settle(st, {"stamp": "2026-12-28 17:46:25"}, None)
    assert "gh_blind" not in st
    assert out and out[0]["key"] == "recovered" and out[0]["ok"] and "170 min" in out[0]["what"]
    assert keeper.gh_settle(st, {"stamp": "2026-12-28 17:47:25"}, None) == []
