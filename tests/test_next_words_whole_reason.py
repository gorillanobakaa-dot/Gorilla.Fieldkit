"""The words for a free place said why no job can start, cut at 110 characters. The reasons end with the command to
run (`fieldkit task watch ID`, `fieldkit route choose --mode multi`), so the cut dropped the one part a person or a
model can act on. No network, no program is started: the function is called with the texts `routing.admit` writes."""
from fieldkit.lifecycle import slotfill

FULL = ("multi mode runs 6 job(s) at once and 6 still run (T-20261227-101501-aa11bb, T-20261227-101502-cc22dd, "
        "T-20261227-101503-ee33ff, T-20261227-101504-ab12cd, T-20261227-101505-ef34ab, T-20261227-101506-cd56ef); "
        "wait for one (`fieldkit task watch ID`) or `fieldkit route choose --mode multi`")
SPENT = ("the 5-hour window is 97% spent ($48.50 of $50); no new job until it falls, or raise window.usd_limit in "
         "routing.yaml")


def test_the_whole_reason_is_said_with_the_command_at_its_end():
    assert len(FULL) > 110 and len(SPENT) > 110, "the old cut would have bitten both"
    assert slotfill.next_words(False, FULL, [], 0) == "cannot start now: " + FULL
    assert slotfill.next_words(False, SPENT, [], 0).endswith("or raise window.usd_limit in routing.yaml")


def test_a_reason_of_several_lines_stays_one_line_and_loses_no_word():
    said = slotfill.next_words(False, "no new job:\n   the processor is hot\n   starts when it cools", [], 0)
    assert said == "cannot start now: no new job: the processor is hot starts when it cools"


def test_no_reason_at_all_is_still_a_sentence():
    assert slotfill.next_words(False, None, [], 0) == "cannot start now: "
    assert slotfill.next_words(False, "", [], 0) == "cannot start now: "


def test_the_other_words_are_what_they_were():
    assert slotfill.next_words(True, "", [], 0) == "no open row in the plan: nothing to start"
    assert slotfill.next_words(True, "", [{"row": "X1"}], 3) == "slot_fill starts row X1 next"
    assert slotfill.next_words(True, "", [], 3).startswith("slot_fill cannot start a row: all 3 open row(s) wait")
