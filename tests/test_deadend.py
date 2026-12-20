"""G16.1: every first-run screen ends with a key or a command to go on; the check fails on a dead end."""
from fieldkit import deadend


def test_old_review_refusal_is_a_dead_end():
    old = "fieldkit review: only the owner, at a real terminal, answers the review (refused because: agent environment)"
    assert not deadend.has_way_on(old)


def test_old_theme_end_is_a_dead_end():
    assert not deadend.has_way_on("Theme\n  Sage Ledger\n\nKept: plum-and-peach")


def test_way_on_lines_pass():
    assert deadend.has_way_on("Kept: x\nNext: fk theme (pick again)   fk (the menu)")
    assert deadend.has_way_on("page 1\n-- page 1/3: Enter next · b back · q stop --")


def test_walk_flags_a_broken_screen():
    rows = deadend.walk([("broken", []), ("fine", [])], runner=lambda a: "nothing here")
    assert [r["ok"] for r in rows] == [False, False]
    assert deadend.walk([("ok", [])], runner=lambda a: "Next: fk man NAME")[0]["ok"]


def test_real_screens_have_a_way_on():
    bad = [r["screen"] for r in deadend.walk() if not r["ok"]]
    assert not bad, bad
