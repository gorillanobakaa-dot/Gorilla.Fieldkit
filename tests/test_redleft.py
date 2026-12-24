"""A workflow left red that GitHub does not wait for is named at the push and stops the tag (2026-12-24: Gorilla
OpenCode v0.1.192 was tagged with its install proof red on two merged requests)."""
import json
import subprocess

import pytest

from fieldkit.method import redleft, tagguard


def _r(name, conclusion, sha="s", event="pull_request", n=1):
    return {"name": name, "id": n, "sha": sha, "event": event, "conclusion": conclusion}


def test_the_newest_ended_run_of_each_workflow_decides():
    assert [r["name"] for r in redleft.newest_red([_r("proof", "failure"), _r("proof", "success"), _r("ci", "success"),
                                                   _r("ci", "failure")])] == ["proof"]


@pytest.mark.parametrize("no_answer", [None, "", "cancelled", "skipped"])
def test_a_run_without_an_answer_does_not_hide_the_red_before_it(no_answer):
    assert redleft.newest_red([_r("proof", no_answer), _r("proof", "timed_out")])


def test_a_release_event_tests_published_files_not_a_commit():
    assert not redleft.newest_red([_r("install", "failure", event="release")])


def test_the_push_names_what_github_does_not_wait_for():
    line = redleft.auto_line([_r("installers-proof", "failure", n=42)], ("test (ubuntu-latest)",))
    assert "installers-proof (run 42)" in line and "test (ubuntu-latest)" in line
    assert redleft.auto_line([_r("ci", "success")], ("x",)) == ""


@pytest.fixture
def repo(tmp_path):
    def g(*a):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                              capture_output=True, text=True).stdout.strip()
    g("init", "-q", "-b", "main")
    shas = []
    for i, tag in enumerate(("v1.0.0", "", "v1.0.1")):
        g("commit", "-q", "--allow-empty", "-m", str(i))
        shas.append(g("rev-parse", "HEAD"))
        if tag:
            g("tag", tag)
    return tmp_path, shas


def _gh(runs, code=0, seen=None):
    def run(argv, **kw):
        if seen is not None:
            seen.append(argv)
        return subprocess.CompletedProcess(argv, code, json.dumps(runs), "boom")
    return run


def test_a_red_on_a_commit_of_this_release_stops_it(repo):
    path, (old, mid, new) = repo
    seen = []
    ok, say = redleft.row(path, new, "o/r", run=_gh([_r("ci", "success", new), _r("installers-proof", "failure", mid, n=9)], seen=seen))
    assert not ok and "installers-proof (run 9)" in say and "since v1.0.0" in say
    assert "--paginate" in seen[0], "the first page of a list is not the list"


def test_reds_of_the_release_before_and_of_open_work_do_not(repo):
    path, (old, mid, new) = repo
    assert redleft.row(path, new, "o/r", run=_gh([_r("a", "failure", old), _r("b", "failure", "f" * 40), _r("c", "success", mid)]))[0]


def test_what_cannot_be_read_is_not_green(repo):
    path, (*_, new) = repo
    assert "could not be read: boom" in redleft.row(path, new, "o/r", run=_gh([], code=1))[1]
    assert not redleft.row(path, "0" * 40, "o/r", run=_gh([]))[0]
    assert not redleft.row(path, new, "", run=_gh([]))[0]


def test_the_release_check_has_the_row(repo, monkeypatch):
    monkeypatch.setattr(redleft, "row", lambda *a, **k: (False, "red: proof"))
    path, (*_, new) = repo
    r = tagguard.check(path, "v1.0.2", dry_run=True, ci=lambda *a, **k: (True, ""))
    assert {"check": "left-red", "ok": False, "say": "red: proof"}.items() <= next(x for x in r["rows"] if x["check"] == "left-red").items()
