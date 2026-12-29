"""G19.533: a test machine keeps its report and its own log also when a test failed (owner, inbox 759)."""
from pathlib import Path

from fieldkit.method import workflowgates

ROOT = Path(__file__).resolve().parent.parent
GOOD = {"steps": [{"name": "keep the shard log (G10.4)", "if": "always()"},
                  {"if": "${{ always() && x }}", "with": {"name": "junit-Linux-1"}}]}


def test_the_test_workflow_keeps_report_and_log_after_a_failed_test():
    assert workflowgates.report_gate(ROOT) is None


def test_a_report_saved_only_on_success_is_named():
    job = {"steps": [GOOD["steps"][0], {"if": "x != 'pull_request'", "with": {"name": "junit-Linux-1"}}]}
    assert workflowgates.unkept_reports({"shard": job}) == ["shard: the report is saved only when every test passed"]


def test_a_test_job_without_its_kept_log_is_named():
    job = {"steps": [{"name": "keep the shard log", "if": "success()"}, GOOD["steps"][1]]}
    assert workflowgates.unkept_reports({"shard": job}) == ["shard: no kept log after a failed or cancelled job"]
    assert workflowgates.unkept_reports({"shard": {"steps": [GOOD["steps"][1]]}}) == ["shard: no kept log after a failed or cancelled job"]


def test_a_job_that_saves_no_report_and_a_good_one_are_not_named():
    assert workflowgates.unkept_reports({"e2e": {"steps": [{"run": "x"}]}, "call": {"uses": "y"}, "shard": GOOD}) == []
