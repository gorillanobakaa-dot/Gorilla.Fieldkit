from fieldkit.desk import base_measure as bm


def fake(text):
    return {"tokens": len(text.split()), "method": "exact:test"}


def test_not_reached_when_more_cards_than_target():
    cards = [{"id": f"t{i}", "title": "x"} for i in range(bm.TARGET_CARDS + 5)]
    d = bm.measure(cards, counter=fake)
    assert d["reached"] is False
    assert d["cards_left"] == 5
    assert d["tokens"] == 2 * len(cards)
    assert "NOT YET" in bm.human(d)


def test_reached_at_target():
    d = bm.measure([{"id": "a", "title": "b"}] * bm.TARGET_CARDS, counter=fake)
    assert d["reached"] is True and d["cards_left"] == 0
    assert d["merged_share"] == 100.0
    assert bm.human(d).startswith("TARGET REACHED")


def test_real_registry_runs():
    from fieldkit.desk import registry
    d = bm.measure(registry.load())
    assert d["cards"] > 0 and d["tokens"] > 0
