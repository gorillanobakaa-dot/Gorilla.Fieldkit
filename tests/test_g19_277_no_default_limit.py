"""G19.277: a scheduled job with no limit key is never stopped on time alone."""
from fieldkit.zero import schedule


def test_g19_277_a_waiting_job_has_no_execution_limit():
    assert schedule._limit_xml({}) == "PT0S"
    assert schedule._limit_systemd({}) == "infinity"
    assert schedule._limit_xml({"limit": 7}) == "PT7M"
    assert schedule._limit_systemd({"limit": 7}) == "420"
