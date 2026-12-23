"""G17.80: an inbox command naming a repository that does not exist is refused."""
from fieldkit.autopilot import inbox


def test_missing_repo_refused():
    why = inbox.repo_problem("gh workflow run x.yml --repo a/Nope", state=lambda s: "missing")
    assert "a/Nope" in why and "404" in why


def test_found_own_unknown_and_no_flag_pass():
    for st in ("found", "own", "unknown"):
        assert inbox.repo_problem("gh run list --repo a/b", state=lambda s, st=st: st) == ""
    assert inbox.repo_problem("fieldkit review", state=lambda s: "missing") == ""


def test_short_flag_and_equals_form():
    assert inbox.repo_problem("gh run list -R a/b", state=lambda s: "missing")
    assert inbox.repo_problem("gh run list --repo=a/b", state=lambda s: "missing")
