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


def test_the_idle_line_counts_a_refused_order_apart():
    rows = [{"row": "X1", "state": "OPEN", "what": "w"}]

    class P:
        def plan_rows(self):
            return rows

    st = {"rows": {"X1": {"refused": 100, "refused_why": "order names a command that does not exist"}}}
    ctx = {"led": {}, "now": 150}
    assert slotfill.idle_reasons(P(), st, ctx).startswith("1 " + slotfill.WAITS_ORDER)
    st["rows"]["X1"]["refused_why"] = "brief refused"
    assert slotfill.idle_reasons(P(), st, ctx).startswith("1 refused, waits")


def test_g19_567_a_count_over_time_is_no_open_step_of_a_job():
    body = ("1. OPEN: G19.486: minutes, one week. Read it from the journal with the tool the row names and write the number, "
            "with the date, here and as one line in row X.\n"
            "2. OPEN (moved from G19.572): three days. Write the number, with the date, here.\n"
            "3. MOVED to row G19.567: a count.\n"
            "4. OPEN: in code: write the test.\n")
    assert slotfill.open_steps(body) == ["4. OPEN: in code: write the test."]
