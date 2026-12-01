"""I-39 increment 4: a resumed job pushes only when a push is the next step."""
import pytest

from fieldkit.method import shipjob


@pytest.mark.parametrize("state,ok,branch,go", [
    ("committed", True, "g/x", True), ("pushed", True, "g/x", True),
    ("planned", True, "g/x", False), ("pr-open", True, "g/x", False), ("merged", True, "g/x", False),
    ("pushed", False, "g/x", False), ("committed", True, "g/other", False),
])
def test_resume_goes_only_to_a_missing_push_or_pr(state, ok, branch, go, monkeypatch):
    monkeypatch.setattr(shipjob, "status", lambda *a: {"ok": ok, "state": state, "branch": "g/x", "next": "n"})
    monkeypatch.setattr(shipjob, "git", lambda *a: type("R", (), {"stdout": branch + "\\n"})())
    assert shipjob.resume(".", "job")[0] is go
