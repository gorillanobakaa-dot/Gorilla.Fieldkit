"""A red shard names its failed tests as annotations, readable without a sign-in (G11.38 follow-up)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github"))
import ci_tests  # noqa: E402


def test_each_failed_test_becomes_one_error_annotation(tmp_path):
    report = tmp_path / "r.xml"
    report.write_text('<testsuites><testsuite><testcase file="tests/a.py" name="ok"/>'
                      '<testcase file="tests/a.py" name="bad"><failure message="assert 50% &#10; == 1"/></testcase>'
                      '<testcase classname="tests.b" name="boom"><error message="x"/></testcase>'
                      '</testsuite></testsuites>', encoding="utf-8")
    assert ci_tests.failure_annotations(report) == [
        "::error title=test failed::tests/a.py::bad: assert 50%25 == 1",
        "::error title=test failed::tests.b::boom: x"]
    assert ci_tests.failure_annotations(report, limit=1) == ci_tests.failure_annotations(report)[:1]
    assert ci_tests.failure_annotations(tmp_path / "missing.xml") == []
