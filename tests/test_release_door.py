"""G12.11: a release goes only through its project's written procedure, and a release that must stop stops in
seconds, before any admission queue."""
import subprocess
import sys

import pytest
import yaml

from fieldkit.autopilot import toolrouter
from fieldkit.cookbook import steps
from fieldkit.method import releasedoor, shiprelease


def book():
    return {"schema": 1, "project": "demo", "params": {"v": "a version", "candidate": "the candidate file"},
            "programs": {"git": "Git"},
            "procedures": [{"id": "release", "title": "Release demo", "steps": [
                {"id": "R1", "does": "Bump the version.", "run": "git fetch", "check": "git rev-parse HEAD",
                 "systems": ["linux", "windows"], "next": "R2"},
                {"id": "R2", "does": "Publish through the one door.",
                 "run": "fieldkit ship gh-release v{v} -- --candidate {candidate}", "check": "git rev-parse HEAD",
                 "systems": ["linux", "windows"], "next": None}]}]}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COOKBOOK_STATE", str(tmp_path / "state"))
    root = tmp_path / "projects"
    (root / "demo").mkdir(parents=True)
    (root / "demo" / "project.yaml").write_text(yaml.safe_dump({"id": "demo", "cwd_markers": ["Demo.Repo"]}), encoding="utf-8")
    (root / "demo" / "cookbook.yaml").write_text(yaml.safe_dump(book()), encoding="utf-8")
    repo = tmp_path / "Demo.Repo"
    repo.mkdir()
    return root, repo


def test_a_release_outside_its_procedure_is_refused_with_the_next_command(world):
    root, repo = world
    r = releasedoor.refusal(repo, "gh-release", root)
    assert r and r["state"] == "release-procedure-required" and r["next"] == "fieldkit cookbook next demo release"
    assert releasedoor.refusal(repo, "release", root)       # no step of this procedure runs `ship release`


def test_the_publish_step_opens_the_door_for_its_own_command_only(world):
    root, repo = world
    steps._write("demo", "release", {"event": "done", "step": "R1"})
    assert releasedoor.refusal(repo, "gh-release", root) is None
    assert releasedoor.refusal(repo, "release", root)        # a different command stays shut at that step


def test_a_repo_with_no_procedure_is_not_held(tmp_path, world):
    root, _ = world
    other = tmp_path / "Unrelated"
    other.mkdir()
    assert releasedoor.refusal(other, "gh-release", root) is None


def test_parse_finds_the_action_and_tag_in_a_command_line():
    assert releasedoor.parse('fieldkit ship release v0.1.185 --hotfix "x"') == ("release", "v0.1.185")
    assert releasedoor.parse(["fieldkit", "ship", "gh-release", "v1.2.3", "--", "--candidate", "f.yaml"]) == ("gh-release", "v1.2.3")
    assert releasedoor.parse("fieldkit ship push --auto") == (None, "")


def test_the_tool_router_turns_back_a_raw_release(monkeypatch):
    monkeypatch.setattr(releasedoor, "refusal", lambda repo, action, root=None: {"error": "no", "next": "fieldkit cookbook next demo release"})
    r = toolrouter.release_door_refusal("fieldkit ship gh-release v1.0.0 -- --candidate f.yaml", ".")
    assert r and r["route"] == "release-outside-procedure" and "cookbook next demo release" in r["use"]
    monkeypatch.setattr(releasedoor, "refusal", lambda repo, action, root=None: None)
    assert toolrouter.release_door_refusal("fieldkit ship gh-release v1.0.0 -- --candidate f.yaml", ".") is None
    assert toolrouter.release_door_refusal("git status", ".") is None


def _git(repo, *a):
    subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)


def _repo(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.name=t", "-c", "user.email=tester", "commit", "-q", "--allow-empty", "-m", "x")
    return repo


def test_the_cheap_preconditions_stop_a_release_with_no_ci_wait(tmp_path):
    repo = _repo(tmp_path)
    rows = shiprelease.precheck("v1.2.3", repo)
    assert rows[-1]["state"] == "STOP" and rows[-1]["check"] == "checkout"      # no origin to equal
    assert shiprelease.precheck("1.2", repo)[0]["check"] == "tag"


def test_release_asks_neither_ci_nor_the_gate_when_a_precondition_fails(tmp_path):
    repo = _repo(tmp_path)
    called = []
    out = shiprelease.release("v1.2.3", repo, wait=0, gh=lambda *a, **k: called.append(a) or ("", ""),
                              gate=lambda *a: called.append(a))
    assert not out["ok"] and not called
    assert [r["check"] for r in out["rows"]][-1] == "checkout"


def test_guarded_refuses_before_any_queue(world):
    root, repo = world
    r = releasedoor.guarded("fieldkit ship gh-release v1.0.0 -- --candidate f.yaml", repo, root=root)
    assert r and r["next"].startswith("fieldkit cookbook next")
    assert releasedoor.guarded([sys.executable, "-V"], repo, root=root) is None


def test_route_itself_turns_back_a_raw_release(monkeypatch):
    monkeypatch.setattr(releasedoor, "refusal", lambda repo, action, root=None: {"error": "no", "next": "fieldkit cookbook next demo release"})
    r = toolrouter.route("fieldkit ship release v1.0.0", cwd=".")
    assert r and r["route"] == "release-outside-procedure"
