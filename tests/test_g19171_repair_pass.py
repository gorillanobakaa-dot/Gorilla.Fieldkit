"""G19.171: a pass after the reviewer's own repair is committed, pushed and answered point by point."""
import types

from fieldkit.lifecycle import acceptline, roles, tasks

REVIEW = "wrong file\n\nTHE WHOLE REVIEW:\n1. add the test\n2. fix the name\n3. update the row"
ALL = "POINT 1: REPAIRED test added\nPOINT 2: REPAIRED renamed\nPOINT 3: REASON the row is closed by Zero"


def claude(text):
    return lambda prompt, **kw: {"ok": True, "result": {"result": text, "total_cost_usd": 1.0}}


def fix(said, commit, why=REVIEW):
    return roles.fix_itself("t", "r", why, "x", cwd=".", claude=claude(said), commit=commit)


def passing(monkeypatch):
    monkeypatch.setattr(roles, "run_acceptance", lambda *a, **k: (True, ""))


def test_a_pass_names_the_pushed_commit(monkeypatch):
    passing(monkeypatch)
    f = fix(ALL, lambda cwd: ("abc1234567", ""))
    assert f["kind"] == "pass" and f["commit"] == "abc1234567" and "abc123456" in f["why"]


def test_no_changed_file_is_not_a_pass(monkeypatch):
    passing(monkeypatch)
    f = fix(ALL, lambda cwd: ("", "nothing was changed"))
    assert f["kind"] == "fix_itself" and "nothing was changed" in f["why"]


def test_an_unanswered_point_is_not_a_pass(monkeypatch):
    passing(monkeypatch)
    f = fix("POINT 1: REPAIRED a\nPOINT 2: REPAIRED b", lambda cwd: ("abc1234567", ""))
    assert f["kind"] == "fix_itself" and "point(s) 3" in f["why"] and f["commit"] == "abc1234567"
    f = fix("POINT 1: REPAIRED a\nPOINT 2: REPAIRED b\nPOINT 3: REASON", lambda cwd: ("abc1234567", ""))
    assert f["kind"] == "fix_itself"                       # a REASON with no words is no answer


def test_the_report_keeps_the_review_and_the_repair_report(monkeypatch):
    passing(monkeypatch)
    f = fix(ALL, lambda cwd: ("abc1234567", ""))
    assert "THE WHOLE REVIEW" in f["last_review"] and "POINT 2" in f["repair_report"]
    assert all(f.get(k) for k in tasks.REPAIR_KEYS)         # the keys both report roads write into the file


def test_commit_repair_says_nothing_was_changed_and_pushes_a_change():
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout="deadbeef\n" if "rev-parse" in cmd else " M a.py\n", stderr="")
    sha, why = roles.commit_repair(".", run=run)
    assert sha == "deadbeef" and any("push" in c for c in calls)
    clean = lambda cmd, **kw: types.SimpleNamespace(returncode=0, stdout="", stderr="")  # noqa: E731
    assert roles.commit_repair(".", run=clean) == ("", "nothing was changed")
    broken = lambda cmd, **kw: types.SimpleNamespace(returncode=128, stdout="", stderr="no repo")  # noqa: E731
    assert roles.commit_repair(".", run=broken)[1].startswith("NOT CHECKED")


def test_the_general_check_as_acceptance_is_said_in_one_line():
    assert "proves nothing about this row" in acceptline.general_warning("fieldkit integration check --repo . --changed origin/main")
    assert acceptline.general_warning("python -m pytest tests/test_x.py") == ""
