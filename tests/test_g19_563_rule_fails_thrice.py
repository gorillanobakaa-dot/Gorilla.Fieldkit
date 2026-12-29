"""G19.563: a keeper rule that fails three rounds in a row is said once; a pass starts a new count."""
from fieldkit.lifecycle import keeper


def _round(st, name, error, n):
    ctx = {"wake": [], "stamp": f"s{n}"}
    keeper.note_rule_run(st, ctx, name, error)
    return ctx["wake"]


def test_one_wake_at_the_third_failure_none_at_the_fourth_and_a_new_count_after_a_pass():
    st = {}
    assert [len(_round(st, "plan_flip", "OSError: disk\nmore", i)) for i in (1, 2)] == [0, 0]
    assert st["rule_fails"]["plan_flip"] == 2                     # the case is there: two failures counted
    third = _round(st, "plan_flip", "OSError: disk\nmore", 3)
    assert len(third) == 1 and "plan_flip" in third[0]["line"] and "OSError: disk" in third[0]["line"]
    assert "more" not in third[0]["line"]                         # the error's first line only
    assert _round(st, "plan_flip", "OSError: disk", 4) == []
    assert _round(st, "plan_flip", "", 5) == [] and "plan_flip" not in st["rule_fails"]
    assert [len(_round(st, "plan_flip", "E: x", i)) for i in (6, 7, 8)] == [0, 0, 1]   # a new streak wakes again


def test_one_rule_does_not_count_for_another():
    st = {}
    for i in (1, 2):
        _round(st, "a", "E: x", i)
    assert _round(st, "b", "E: x", 3) == [] and st["rule_fails"] == {"a": 2, "b": 1}


def test_the_wake_kind_is_named():
    from pathlib import Path
    assert "  rulefail:" in (Path(keeper.__file__).parent / "wakes.yaml").read_text(encoding="utf-8")
