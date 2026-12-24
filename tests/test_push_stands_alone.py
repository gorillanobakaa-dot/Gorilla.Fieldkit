"""G17.23: in 24 hours the push of a job was refused 197 times because something stood on the same line, and 20 times
because the job's folder had no branch. Every text that starts or wakes a job names the push the guard lets through."""
import re

from fieldkit.autopilot import hardlines
from fieldkit.lifecycle import batchrows, keeper, slotfill

PR = {"number": 7, "headRefName": "fix/a", "headRefOid": "a" * 40}


def _texts():
    return {"start": slotfill.BRIEF, "go on": batchrows.prompt(["F4"], "T-1-work"),
            "red PR": keeper.fix_brief(PR, "F4", ["tests/test_a.py::test_b"], ["E  boom"])}


def test_every_job_text_says_the_push_is_a_call_of_its_own():
    for name, text in _texts().items():
        assert slotfill.PUSH_ALONE in text, name


def test_the_push_a_job_is_told_to_type_is_one_the_guard_asks_the_mandate_about():
    told = re.findall(r"`(fieldkit ship push[^`]*)`", slotfill.PUSH_ALONE)
    assert told and all(hardlines._one_statement(c) and hardlines.SHIP.match(c) for c in told)
    assert not hardlines._one_statement("git add -A && " + told[0]), "the chained form is the refused one"


def test_a_new_job_makes_its_branch_first_and_knows_the_refused_calls():
    text = slotfill.BRIEF.format(row="F4", repo="r", short="s", text="t", state="OPEN")
    assert text.index("git switch -c fix/") < text.index("fieldkit ship push --auto")
    for word in ("`sleep`", "`pytest`", "one program per file", "`git push`"):
        assert word in text
