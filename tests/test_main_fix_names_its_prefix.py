"""G18.33: the refusal of the lesson gate names the branch prefix it matched and says how to get out."""
from fieldkit.method import mainfix


def test_refusal_names_the_prefix_and_the_way_out():
    why = mainfix.is_main_fix("fix/main-fix-gate-reads-a-tag", [])
    assert "fix/main-" in why and "rename" in why


def test_other_branch_names_are_not_matched():
    assert mainfix.is_main_fix("fix/lesson-gate-x", ["plain subject"]) == ""
