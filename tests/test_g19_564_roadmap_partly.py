"""G19.564: a part-done row reads PARTLY with its done steps of all steps, never NOT STARTED."""
from fieldkit.roadmap import core

ROW = "1. DONE (abc): one\n2. OPEN: two\n3. DONE: three\n4. MISSING: four\n"


def test_step_counts_read_the_numbered_marks():
    assert core.step_counts(ROW) == (2, 4)
    assert core.step_counts("no steps") == (0, 0)


def test_a_part_done_row_is_doing_and_says_partly_with_its_count():
    facts = {"rows": {"G1": "OPEN (cut out)"}, "steps": {"G1": core.step_counts(ROW)}, "live_rows": []}
    stage = {"id": "s1", "title": "Stage one", "row": "G1"}
    assert core.derived_state(stage, facts) == "doing"
    assert core.partly_words(stage, facts, core.words("en")) == "PARTLY (2 of 4 steps)"
    # the case is there: with no step count the same row is NOT STARTED
    assert core.derived_state(stage, dict(facts, steps={})) == "todo"
    assert core.partly_words(stage, dict(facts, steps={}), core.words("en")) == ""


def test_the_page_shows_partly_in_the_terminal_and_the_file_form():
    facts = {"rows": {"G1": "OPEN"}, "steps": {"G1": (3, 6)}, "live_rows": []}
    stage = {"id": "s1", "title": "Stage one", "row": "G1"}
    m = {"cfg": {"name": "x"}, "facts": facts, "warns": [], "notes": [], "unread": {},
         "stages": [dict(stage, _state=core.derived_state(stage, facts))]}
    for text in (True, False):
        page = "\n".join(core.render(m, "en", now=0, text=text))
        assert "PARTLY (3 of 6 steps)" in page and "NOT STARTED" not in page


def test_the_page_counts_steps_of_part_done_stages_under_the_stage_bar():
    facts = {"rows": {"G1": "OPEN"}, "steps": {"G1": (3, 6)}, "live_rows": []}
    stage = {"id": "s1", "title": "Stage one", "row": "G1"}
    m = {"cfg": {"name": "x"}, "facts": facts, "warns": [], "notes": [], "unread": {},
         "stages": [dict(stage, _state=core.derived_state(stage, facts))]}
    page = "\n".join(core.render(m, "en", now=0, text=True))
    assert "Steps done in part-done stages: [##########..........] 3/6" in page
    m["facts"] = dict(facts, steps={})
    assert "part-done stages" not in "\n".join(core.render(m, "en", now=0, text=True))
