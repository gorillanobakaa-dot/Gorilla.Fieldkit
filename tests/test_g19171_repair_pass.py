"""G19.171: a pass after the reviewer's own repair is committed, pushed and answered point by point."""
import sys
import types

import pytest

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


@pytest.fixture
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "room").mkdir()
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    monkeypatch.setattr(tasks, "board", lambda *a, **k: None)
    return tmp_path


def started(tmp_path, accept):
    b = tmp_path / "brief.md"
    b.write_text("# Alpha bravo Plan item G15.4.\n\nPlan item G15.4.\nFix the thing.\nmore", encoding="utf-8")
    return tasks.start(b, cwd=tmp_path, launch=lambda a: {"pid": 2 ** 22 + 1, "log": "L"}, accept=accept,
                       worktree=lambda repo, tid: (None, "none"))


def test_the_stored_record_keeps_commit_review_and_repair_report(iso):
    t = started(iso, f"{sys.executable} -c \"print(1)\"")
    rev = lambda *a, **k: {"kind": "fix_itself", "why": REVIEW}          # noqa: E731
    fixer = lambda *a, **k: {"kind": "pass", "why": "ok", "commit": "abc1234567", "repair_report": ALL,  # noqa: E731
                             "last_review": REVIEW}
    rec = tasks.report(t["id"], "done", note="claim", reviewer=rev, fixer=fixer)
    stored = tasks.ledger()[t["id"]]
    for r in (rec, stored):
        assert r["verdict"] == "pass" and r["commit"] == "abc1234567"
        assert r["repair_report"] == ALL and r["last_review"] == REVIEW
    assert stored["verdict"] == rec["verdict"]                         # the verdict `task status` reads is the file's


def test_the_close_road_keeps_the_repair_too(iso):
    t = started(iso, f"{sys.executable} -c \"print(1)\"")
    gate = lambda tid, task, note: {"kind": "pass", "why": "ok", "commit": "abc1234567",      # noqa: E731
                                    "repair_report": ALL, "last_review": REVIEW}
    tasks._close(t, "done", "claim", "", "test", gate)
    stored = tasks.ledger()[t["id"]]
    assert stored["commit"] == "abc1234567" and stored["repair_report"] == ALL and stored["last_review"] == REVIEW


def test_task_start_names_the_general_check_once(iso):
    t = started(iso, "fieldkit integration check --repo . --changed origin/main")
    assert [w for w in t["warnings"] if "proves nothing about this row" in w].__len__() == 1
    assert not any("proves nothing" in w for w in started(iso / "x" if (iso / "x").mkdir() is None else iso,
                                                          f"{sys.executable} -m pytest tests/t.py").get("warnings", []))


def test_a_failed_push_is_committed_but_not_pushed(monkeypatch):
    passing(monkeypatch)
    def run(cmd, **kw):
        pushed = "ship" in cmd
        return types.SimpleNamespace(returncode=1 if pushed else 0, stdout="deadbeef\n" if "rev-parse" in cmd else " M a\n",
                                     stderr="no network" if pushed else "")
    sha, why = roles.commit_repair(".", run=run)
    assert sha == "" and "committed but not pushed" in why
    f = roles.fix_itself("t", "r", REVIEW, "x", cwd=".", claude=claude(ALL),
                         commit=lambda cwd: roles.commit_repair(cwd, run=run))
    assert f["kind"] == "fix_itself" and "committed but not pushed" in f["why"]
