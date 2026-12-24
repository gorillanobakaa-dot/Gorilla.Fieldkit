"""P18 stage 5: `python -m fieldkit X` and `fieldkit X` are one recipe step, so one flow replays as one (capture/recipes.py)."""
from fieldkit.capture import recipes as R


def test_module_and_short_form_of_one_tool_are_one_step():
    assert R.step_family("python -m fieldkit size recycle C:/x") == R.step_family("fieldkit size recycle C:/x")
    assert R.step_family("py -m fieldkit testcost staged") == "fieldkit testcost"


def test_other_python_modules_keep_their_own_step():
    assert R.step_family("python -m pytest -q tests") == "python -m pytest"
    assert R.step_family("git fetch -q origin") == "git fetch"


def test_one_flow_written_both_ways_replays():
    steps = [{"family": f} for f in ("git fetch", "fieldkit size", "fieldkit ship")]
    acts = [(R.step_family(c), "", False, "", "") for c in
            ("git fetch -q origin", "python -m fieldkit size find x", "fieldkit ship push --auto")]
    assert R.replay(steps, acts)["ok"]


def test_template_keeps_the_case_of_a_flag():
    assert R.template("git add -A") == "git add -A"
    assert R.template("git add -A") != R.template("git add -a")
