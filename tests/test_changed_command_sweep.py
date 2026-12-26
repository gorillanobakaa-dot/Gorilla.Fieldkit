"""G19.173: a change to the code behind an fk short name runs that name through the message rules, in its own CI.

The whole sweep (tests/test_command_sweep_1..4.py) costs 17 minutes, so it runs only for what every command feels. Any
other change under fieldkit/ comes here: shortname.affected() reads which names run a changed file, and only they run."""
import functools
import json
import os
from pathlib import Path

import pytest

from fieldkit import testcost
from fieldkit.method import shortname, tester_path

ROOT = Path(__file__).resolve().parents[1]
PARTS = 8                                            # one test may take 5 minutes; all 1,721 names take 17


def whole_sweep_runs(selection):
    """Did this CI run choose the whole sweep too? SELECTION is the file of the job that chose the tests."""
    if not selection.is_file():
        return False
    tests = json.loads(selection.read_text(encoding="utf-8"))["tests"]
    return tests is None or "tests/test_command_sweep_1.py" in tests


@functools.lru_cache(maxsize=1)
def names():
    return shortname.affected(ROOT, testcost.changed_files(ROOT, "origin/main"))


@pytest.mark.xdist_group("changed-command-sweep")    # one worker: the half minute of reading is paid once
@pytest.mark.skipif(not os.environ.get("CI"), reason="runs fk commands: only on a throwaway test machine")
@pytest.mark.parametrize("part", range(PARTS))
def test_every_short_name_the_change_runs_says_what_happened(part):
    if whole_sweep_runs(Path(os.environ.get("RUNNER_TEMP", ".")) / "fieldkit-selection.json"):
        pytest.skip("the whole sweep runs in this CI run")
    offenders = shortname.offenders(ROOT, names()[part::PARTS])
    assert not offenders, tester_path.told(offenders)
