"""fk gh reds (G12.11): the tests fail when a red job is not sorted by its signature, a class loses its gate, an
unknown red is hidden instead of named UNRECOGNISED, a finished job's log is read twice, or a GitHub refusal is
reported as zero reds instead of NOT MEASURED."""
import json

import pytest

from fieldkit.github import ghreds

LOG_KNOWN = "##[error]boom\nE   x\nFAILED tests/test_a.py::test_b - AssertionError: no\n"
LOG_ODD = "##[error]Process completed with exit code 7: zorbulator flux inversion\n"


class Fake:
    def __init__(self, runs_ok=True):
        self.log_calls = 0
        self.runs_ok = runs_ok

    def __call__(self, *args):
        path = args[1]
        if path.endswith("/logs"):
            self.log_calls += 1
            return 0, LOG_KNOWN if "/jobs/11/" in path else LOG_ODD
        return 1, "no"

    def json(self, *args):
        path = [a for a in args if a.startswith("repos/")][0]
        if path.endswith("/actions/runs"):
            if not self.runs_ok:
                return None, "HTTP 401: bad credentials"
            return {"workflow_runs": [{"id": 1, "name": "tests", "html_url": "u1", "created_at": "2026-12-01T00:00:00Z"}]}, ""
        return {"jobs": [{"id": 11, "name": "linux", "conclusion": "failure", "html_url": "j11"},
                         {"id": 12, "name": "windows", "conclusion": "failure", "html_url": "j12"},
                         {"id": 13, "name": "mac", "conclusion": "success"}]}, ""


@pytest.fixture
def known(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path))
    monkeypatch.setattr(ghreds, "gates_of_signatures", lambda: {"pytest-fail": "tests-fast", "nogate-sig": None})

    def fake_classify(text):
        return ("pytest-fail", "FAILED tests/test_a.py") if "FAILED tests/" in text else (ghreds.UNRECOGNISED, text[:40])
    monkeypatch.setattr(ghreds, "classify_log", fake_classify)


def test_failed_jobs_are_sorted_by_signature_with_their_gate(known):
    res = ghreds.reds_view("o/r", 86400 * 180, gh=Fake(), now=1.8e9)
    by = {c["class"]: c for c in res["classes"]}
    assert by["pytest-fail"]["count"] == 1 and by["pytest-fail"]["gate"] == "tests-fast"
    assert by[ghreds.UNRECOGNISED]["count"] == 1 and res["unrecognised"] == 1
    assert "mac" not in json.dumps(res)                       # a green job is not a red
    page = ghreds.render(res)
    assert "gate: tests-fast" in page and "write a signature" in page
    assert page.splitlines()[-1] == "NEXT: fk triage --show"


def test_a_finished_job_log_is_read_once(known):
    gh = Fake()
    ghreds.reds_view("o/r", 86400, gh=gh, now=1.8e9)
    ghreds.reds_view("o/r", 86400, gh=gh, now=1.8e9)
    assert gh.log_calls == 2                                   # two jobs, read once each across two passes


def test_a_refused_run_list_is_not_measured_not_zero(known):
    res = ghreds.reds_view("o/r", 86400, gh=Fake(runs_ok=False), now=1.8e9)
    assert res["stopped"] and "401" in res["stopped"]
    assert "NOT MEASURED" in ghreds.render(res)


def test_a_class_without_gate_is_named(known, monkeypatch):
    monkeypatch.setattr(ghreds, "classify_log", lambda t: ("nogate-sig", "x"))
    res = ghreds.reds_view("o/r", 86400, gh=Fake(), now=1.8e9)
    assert res["no_gate"] == ["nogate-sig"]
    assert "NO GATE" in ghreds.render(res)


def test_real_signatures_classify_a_pytest_failure():
    cls, first = ghreds.classify_log("Traceback\nFAILED tests/test_x.py::test_y - AssertionError: boom\n")
    assert first                                              # an error line was pulled out
    assert isinstance(cls, str) and cls


class FakeMatrix(Fake):
    """A matrix run with 101 jobs: the failed one is on page 2, which the old reader never asked for."""

    def json(self, *args):
        path = [a for a in args if a.startswith("repos/")][0]
        if path.endswith("/actions/runs"):
            return super().json(*args)
        if "page=2" in path:
            return {"jobs": [{"id": 11, "name": "linux-101", "conclusion": "failure", "html_url": "j11"}]}, ""
        return {"jobs": [{"id": 100 + i, "name": f"ok{i}", "conclusion": "success"} for i in range(100)]}, ""


def test_failed_job_on_second_page_is_counted(known):
    res = ghreds.reds_view("o/r", 86400, gh=FakeMatrix(), now=1.8e9)
    assert sum(c["count"] for c in res["classes"]) == 1
