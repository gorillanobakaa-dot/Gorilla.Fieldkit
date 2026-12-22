"""P134: the flaky-repeat workflow is manual only and names both flaky tests."""
from pathlib import Path

import yaml

TEXT = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "flaky-repeat.yml").read_text(encoding="utf-8")


def test_flaky_repeat_is_manual_only():
    """Read the triggers themselves: the shared concurrency form (test_ci_slots) names pull_request in an
    expression, which is not a trigger. Any trigger besides workflow_dispatch fails (push, schedule, PR, ...)."""
    wf = yaml.safe_load(TEXT)
    on = wf.get("on") or wf.get(True)
    assert list(on) == ["workflow_dispatch"], on


def test_flaky_repeat_names_both_flaky_tests_and_both_systems():
    for needle in ("test_put_retries_by_itself_after_a_drop", "test_a_dead_holder_is_taken_over_at_once",
                   "windows-latest", "ubuntu-latest"):
        assert needle in TEXT
