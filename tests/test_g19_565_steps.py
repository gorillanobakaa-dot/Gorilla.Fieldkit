"""G19.565 steps 4 and 5: open steps become rows of their own; two changes to one row file join step by step."""
from fieldkit.lifecycle import stepcut
from fieldkit.method import mergedriver as md

ROW_FILE_TEXT = "---\nstate: PARTLY\nplan: G19\n---\n# R\n\n1. DONE: a.\n2. OPEN: b\n   more\n3. OPEN: c.\n4. OPEN: d.\n5. OPEN: the public release.\n\nDone when: x.\n"


def test_three_open_steps_are_cut_into_rows_of_their_own():
    row, new = stepcut.cut("G19.900", ROW_FILE_TEXT)
    assert sorted(new) == ["G19.900-step2.md", "G19.900-step3.md", "G19.900-step4.md"]
    assert "2. CUT: its own row G19.900-step2" in row and "5. OPEN: the public release." in row
    assert "   more" in new["G19.900-step2.md"] and "1. OPEN: b" in new["G19.900-step2.md"]


def test_a_row_with_two_open_steps_is_left_alone():
    text = ROW_FILE_TEXT.replace("3. OPEN: c.", "3. DONE: c.").replace("4. OPEN: d.", "4. DONE: d.")
    assert stepcut.cut("G19.900", text) == (text, {})


def test_two_changes_to_different_steps_of_one_row_join():
    ours = ROW_FILE_TEXT.replace("2. OPEN: b", "2. DONE: b")
    theirs = ROW_FILE_TEXT.replace("3. OPEN: c.", "3. DONE: c.")
    out = md.merge_planrow(ROW_FILE_TEXT, ours, theirs)
    assert "2. DONE: b" in out and "3. DONE: c." in out


def test_a_step_one_side_marks_done_wins_over_a_changed_open_text():
    ours = ROW_FILE_TEXT.replace("4. OPEN: d.", "4. DONE: d, on main.")
    theirs = ROW_FILE_TEXT.replace("4. OPEN: d.", "4. OPEN: d, reworded.")
    assert "4. DONE: d, on main." in md.merge_planrow(ROW_FILE_TEXT, ours, theirs)
