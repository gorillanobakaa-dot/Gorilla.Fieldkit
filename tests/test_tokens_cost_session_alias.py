from fieldkit.tokens import cost_daily


def test_cost_session_routes_to_session_cost(monkeypatch):
    seen = []
    monkeypatch.setattr(cost_daily.sc, "main", lambda argv: seen.append(argv) or 0)
    assert cost_daily.main(["session", "--list", "1"]) == 0
    assert seen == [["--list", "1"]]
