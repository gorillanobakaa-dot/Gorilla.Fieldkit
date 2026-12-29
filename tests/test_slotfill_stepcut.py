"""G19.539: an open step in a job order is never cut inside a command (the cut made a command that does not exist)."""
from fieldkit.lifecycle import slotfill

LONG = ("4. PARTLY (2026-12-27 23:15): `livehere.settle` takes a live change off when the required tests of its open "
        "pull request failed on GitHub; it runs at every real `ship push --auto` and at `fieldkit installed live --list`; more words")


def test_a_long_step_is_cut_before_the_command_it_would_split():
    cut = slotfill.short_step(LONG)
    assert len(LONG) > 200 and cut.count("`") % 2 == 0 and "`fieldkit ins" not in cut
    assert cut.startswith("4. PARTLY") and cut.endswith("and at ... (the row file has the whole step)")


def test_a_long_step_without_a_command_is_cut_at_a_space_and_a_short_one_stays_whole():
    plain = "5. OPEN: " + "word " * 60
    assert slotfill.short_step(plain) == (plain[:200].rsplit(" ", 1)[0] + " ... (the row file has the whole step)")
    assert slotfill.short_step("5. OPEN: run `fieldkit installed live --list`") == "5. OPEN: run `fieldkit installed live --list`"


def test_the_open_steps_of_a_row_carry_no_half_command():
    body = "Steps\n1. DONE: x\n" + LONG + "\n5. OPEN: short\n6. OPEN: the release page says it\n"
    steps = slotfill.open_steps(body)
    assert len(steps) == 2 and steps[1] == "5. OPEN: short" and all(s.count("`") % 2 == 0 for s in steps)
