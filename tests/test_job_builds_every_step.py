"""G19.565: a job is told to build every open step of its row in one go, as one pull request."""
from fieldkit.lifecycle import slotfill

ROW = """---
state: PARTLY
plan: G19
---
# G19.900 A row of three steps

1. DONE: the first.
2. OPEN: the second.
3. OPEN: the third.
4. OPEN: the next public release.
"""


def _order():
    row = slotfill.row_of_text("G19.900", ROW)
    return slotfill.brief_text(row, ROW)


def test_the_order_asks_for_every_open_step_in_one_pull_request():
    text = _order()
    assert "Build EVERY open step you can in this one job" in text
    assert "ONE pull request" in text
    assert "Do ALL of these steps in this job, in one pull request." in text
    assert "- 2. OPEN: the second." in text and "- 3. OPEN: the third." in text


def test_the_order_no_longer_asks_for_the_first_stage_only():
    assert "first stage that fits in one PR" not in _order()


def test_a_step_no_job_can_do_is_left_with_its_reason():
    text = _order()
    assert "name each step you left and why" in text
    assert "ROWS: X=partly:PR_NUMBER" in text


def test_the_order_forbids_new_plan_rows_and_names_the_ideas_list():
    text = _order()
    assert "Add NO new plan row" in text
    assert "fieldkit ideas add TITLE --why WORDS" in text
