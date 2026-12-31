"""2026-12-31: a keeper round asks GitHub from its own program; a doubt always ends at the `gh` program, as before."""
import json
import subprocess

import pytest

from fieldkit.core import installed
from fieldkit.github import inproc
from fieldkit.lifecycle import jobtruth, slotfill
from fieldkit.method import mainred, train

S = "o/r"
LIST = ("pr", "list", "-R", S, "--state", "open", "--limit", "1000", "--json")
CHECK = {"__typename": "CheckRun", "name": "test", "status": "IN_PROGRESS", "conclusion": None, "startedAt": "T1", "completedAt": None,
         "detailsUrl": "u", "checkSuite": {"workflowRun": {"workflow": {"name": "tests"}}}}
STATE = {"__typename": "StatusContext", "context": "door", "state": "SUCCESS", "targetUrl": None, "createdAt": "T2"}
NODE = {"number": 7, "title": "x", "labels": {"nodes": [{"name": "train"}]}, "files": {"nodes": [{"path": "a.py"}]},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"nodes": [CHECK, STATE]}}}}]}}


class Reader:
    """GitHub as a round's own reader sees it; keeps what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def json(self, *args):
        self.asked.append(args)
        d = self.answers.pop(0) if self.answers else None
        return d, "" if d is not None else "HTTP 502"


@pytest.fixture
def world(monkeypatch):
    """-> set(answers...) -> the reader of a round where this program may ask."""
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)

    def give(*answers):
        r = Reader(*answers)
        slotfill.round_keep(("gh-reader",), r)
        return r
    with inproc.allowed(env={}), slotfill.one_round():
        yield give


def _open(*nodes, more=False):
    return {"data": {"repository": {"found": {"pageInfo": {"hasNextPage": more}, "nodes": list(nodes)}}}}


def test_the_open_list_has_the_shape_of_gh(world):
    r = world(_open(NODE))
    row, = inproc.answer((*LIST, "number,title,labels,files,statusCheckRollup"))
    assert row["number"] == 7 and row["labels"] == [{"name": "train"}] and row["files"] == [{"path": "a.py"}]
    assert row["statusCheckRollup"] == [
        {"__typename": "CheckRun", "name": "test", "status": "IN_PROGRESS", "conclusion": "", "startedAt": "T1",
         "completedAt": inproc.NO_TIME, "detailsUrl": "u", "workflowName": "tests"},
        {"__typename": "StatusContext", "context": "door", "state": "SUCCESS", "startedAt": "T2", "targetUrl": ""}]
    assert "states:OPEN" in str(r.asked)


def test_no_open_request_is_an_answer_and_starts_no_program(world):
    world(_open())
    assert inproc.answer((*LIST, "number")) == []


@pytest.mark.parametrize("answer", [_open(NODE, more=True), dict(_open(NODE), errors=[{"message": "limits"}]), None, {"data": None}])
def test_a_cut_refused_or_failed_list_is_left_to_gh(world, answer):
    world(answer)
    assert inproc.answer((*LIST, "number")) is None


@pytest.mark.parametrize("args", [
    (*LIST, "number,commits"), ("pr", "list", "-R", S, "--state", "closed", "--limit", "40", "--json", "number"),
    ("pr", "list", "-R", S, "--state", "open", "--search", "Plan: in:title", "--json", "title"),
    (*LIST, "number", "--jq", "length"), ("pr", "view", "x/branch", "-R", S, "--json", "state"),
    ("pr", "merge", "7", "-R", S), ("api", "-X", "POST", "repos/o/r/x"), ("api", "repos/o/r/x", "--jq", ".sha"),
    ("api", "repos/o/r/actions/jobs/1/logs"), ("run", "view", "1", "-R", S, "--json", "jobs"),
    ("run", "list", "-R", S, "--limit", "200", "--json", "databaseId"), ("run", "list", "-R", S, "--json", "workflowName"),
    ("run", "list", "-R", S, "--workflow", "The tests", "--json", "databaseId")])
def test_a_question_it_does_not_know_is_left_to_gh(world, args):
    r = world(*[{"data": {}}] * 3)
    assert inproc.answer(args) is None and not r.asked


def test_a_search_over_all_and_one_request(world):
    r = world({"data": {"found": {"pageInfo": {"hasNextPage": False}, "nodes": [{"number": 7, "state": "MERGED"}]}}},
              {"data": {"repository": {"pullRequest": {"state": "OPEN"}}}},
              {"data": {"repository": {"pullRequest": {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {
                  "nodes": [STATE] * inproc.PAGE}}}}]}}}}})
    found = inproc.answer(("pr", "list", "-R", S, "--state", "all", "--search", "updated:>=T", "--limit", "1000", "--json", "number,state"))
    assert found == [{"number": 7, "state": "MERGED"}] and "q=repo:o/r is:pr updated:>=T" in r.asked[0]
    assert inproc.answer(("pr", "view", "7", "-R", S, "--json", "state")) == {"state": "OPEN"}
    assert inproc.answer(("pr", "view", "7", "-R", S, "--json", "statusCheckRollup")) is None       # a cut list of checks


def test_runs_have_the_names_of_gh_and_a_cut_list_is_left_to_gh(world):
    run = {"id": 5, "head_sha": "a", "conclusion": None, "status": "queued", "run_attempt": 2}
    r = world({"workflow_runs": [run], "total_count": 900}, {"workflow_runs": [run], "total_count": 1},
              {"workflow_runs": [run], "total_count": 31})
    ask = ("run", "list", "-R", S, "--workflow", "tests.yml", "--branch", "main", "--limit", "30", "--json", "databaseId,headSha,conclusion,attempt")
    assert inproc.answer(ask) == [{"databaseId": 5, "headSha": "a", "conclusion": "", "attempt": 2}]
    assert "workflows/tests.yml/runs?" in r.asked[0][1] and "branch=main" in r.asked[0][1]
    state = ("run", "list", "-R", S, "--status", "queued", "--limit", "1000", "--json", "databaseId")
    assert inproc.answer(state) == [{"databaseId": 5}] and inproc.answer(state) is None


@pytest.mark.parametrize("env", [{"CI": "true"}, {"PYTEST_CURRENT_TEST": "x"}, {"FIELDKIT_GH": "fake"}])
def test_a_test_a_runner_and_a_stand_in_never_ask_the_net(env):
    with inproc.allowed(env=env), slotfill.one_round():
        slotfill.round_keep(("gh-reader",), Reader(_open()))
        assert inproc.answer((*LIST, "number")) is None


def test_it_asks_only_inside_a_round_that_is_allowed_and_not_hidden(monkeypatch):
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)

    def ask():
        slotfill.round_keep(("gh-reader",), Reader(_open()))
        return inproc.answer((*LIST, "number"))
    with slotfill.one_round():
        assert ask() is None                                 # nobody allowed it
    with inproc.allowed(env={}):
        assert ask() is None                                 # no round
        with slotfill.one_round():
            assert ask() == []
            monkeypatch.setenv("FIELDKIT_AUTOPILOT", "1")    # an unattended job has no sign-in, on purpose
            assert ask() is None
    assert not inproc._ON


def test_the_round_takes_the_answer_and_an_injected_runner_is_never_passed_by(world, tmp_path, monkeypatch):
    monkeypatch.setattr(train.GH, "__init__", lambda self, run: self.__dict__.update(repo=".", slug=S, run=run))
    monkeypatch.setattr(train.fkproc, "run", lambda *a, **k: pytest.fail(f"a program started: {a}"))
    world(_open(NODE), {"object": {"sha": "a" * 40}}, {"state": "open"})
    own = train.GH(train.fkproc.run)
    assert own._json(*LIST, "number") == [{"number": 7}] and own.base_head() == "a" * 40
    assert jobtruth._gh(["api", "repos/o/r/pulls/7"]) == {"state": "open"}
    r = world(_open(NODE))
    other = train.GH(lambda *a, **k: subprocess.CompletedProcess(a, 0, "[]", ""))
    assert other._json(*LIST, "number") == [] and not r.asked


def test_main_is_asked_of_git_when_the_web_does_not_say(world, monkeypatch):
    monkeypatch.setattr(installed, "_git", lambda *a: (0, "b" * 40 + "\trefs/heads/main", ""))
    monkeypatch.setattr(installed, "origin_of", lambda tree: "https://github.com/o/r.git")
    r = world({"object": {"sha": "a" * 40}})
    assert installed.remote_main("t", "cd") == "a" * 40 and r.asked == [("api", "repos/o/r/git/ref/heads/main")]
    slotfill.round_forget("remote_main")
    world()
    assert installed.remote_main("t", "cd") == "b" * 40
    slotfill.round_forget("remote_main")
    monkeypatch.setattr(installed, "origin_of", lambda tree: "https://gitlab.com/o/r.git")
    r = world({"object": {"sha": "a" * 40}})
    assert installed.remote_main("t", "cd") == "b" * 40 and not r.asked


def test_a_green_main_is_known_from_the_short_list(monkeypatch, tmp_path):
    monkeypatch.setattr(mainred, "failed_shas", lambda: ())
    monkeypatch.setattr(mainred, "_failed_jobs_when_red", lambda *a: {})

    class Gh:
        slug, asked = S, []

        def __init__(self, first):
            self.runs = [{"status": "completed", "conclusion": first, "headSha": "n", "event": "push", "databaseId": 900}]
            self.runs += [{"status": "completed", "conclusion": "failure" if i < 40 else "success", "headSha": f"s{i}", "event": "push",
                           "databaseId": 800 - i} for i in range(60)]
            self.asked = []

        def _json(self, *args):
            if args[0] == "api":
                return {}
            self.asked.append(int(args[args.index("--limit") + 1]))
            return self.runs[:self.asked[-1]]
    green, red = Gh("success"), Gh("failure")
    out = mainred.read(green)
    assert out["state"] == "green" and out["last_green"] == "n" and green.asked == [30] and len(out["newest_runs"]) == 30
    out = mainred.read(red)
    assert out["state"] == "red" and out["last_green"] == "s40" and red.asked == [30, 200]


def test_the_words_of_a_call():
    assert inproc.words(("-R", "x", "--json", "y"), ("-R", "--json")) == {"-R": "x", "--json": "y"}
    assert inproc.words(("-R", "x", "--web"), ("-R", "--web")) is None and inproc.words(("--jq", "x"), ("-R",)) is None
    assert json.dumps(inproc._fields("number,files")) and inproc._fields("number,commits") == ""
