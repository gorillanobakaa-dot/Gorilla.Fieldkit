"""Plan G8.1: the number of incomplete public cards only goes down."""
from fieldkit.desk import card_debt


def test_no_new_incomplete_card_and_no_mended_line_left():
    new, mended = card_debt.compare(card_debt.current(), card_debt.load())
    assert not new, f"a public card is incomplete; complete it: {new}"
    assert not mended, f"mended: run `python -m fieldkit.desk.card_debt --write`: {mended}"


def test_an_incomplete_new_card_is_named():
    bad = {"id": "n", "title": "x", "inputs": [], "safety": "unknown", "entry": [], "tests": []}
    now = card_debt.current([bad], {"n"})
    assert card_debt.compare(now, {})[0] == {"n": ["safety", "start", "test"]}


def test_the_example_holds_the_required_inputs():
    card = {"entry": ["python", "a.py"], "inputs": [{"name": "dry", "flag": "--dry", "required": False},
                                                   {"name": "path", "flag": None, "required": True},
                                                   {"name": "out file", "flag": "--out", "required": True}]}
    assert card_debt.example(card) == "python a.py PATH --out OUT_FILE"
    assert card_debt.example({"entry": []}) == ""
