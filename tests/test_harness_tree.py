"""G17.115: every harness is one tree; no GitHub or session command is missing from it; a changing command is only shown."""
import io
import json
import sys

import pytest

from fieldkit import harness
from fieldkit.aliases import load as aliases
from fieldkit.session import cli as session_cli
from fieldkit.session.core import ROUTES

GITHUB = {"gh", "ship", "kpi", "github", "ci", "mainred", "strikes", "keeper"}


def verbs(tree):
    return [c["verb"] for p in tree["parts"] for c in p["commands"]]


def test_every_github_short_name_stands_in_the_tree_once():
    tree = harness.load("github")
    runs = [c["run"] for p in tree["parts"] if p["id"] != "shared" for c in p["commands"]]
    known = aliases()[0]
    missing = [n for n, e in known.items() if e["run"].split()[0] in GITHUB and e["run"] not in runs]
    assert missing == [], "add these to a branch of fieldkit/harness/trees/github.yaml"
    assert len(set(runs)) == len(runs)


def test_every_session_verb_stands_in_a_tree():
    here = [v for v in verbs(harness.load("session")) if "/" not in v]
    assert sorted(here + ["refusals", "kpi"]) == sorted(ROUTES)
    assert {"refusals", "kpi"} <= set(verbs(harness.load("github")))


@pytest.mark.parametrize("name", harness.names())
def test_a_word_has_one_meaning_and_every_command_exists(name):
    from fieldkit.autopilot.toolrouter import unknown_verb_refusal
    tree = harness.load(name)
    words = verbs(tree) + [p["id"] for p in tree["parts"]]
    assert len(set(words)) == len(words)
    for p in tree["parts"]:
        assert p["ask"].endswith("?")
        for c in p["commands"]:
            assert c["does"], c
            if c["run"]:
                assert not unknown_verb_refusal(f"python -m fieldkit {c['run']}"), c


def test_the_tree_is_drawn_like_folders(monkeypatch):
    tree = {"door": "fk x", "title": "X", "parts": [
        {"id": "a", "title": "A", "ask": "Why?", "commands": [
            {"verb": "one", "does": "first " * 60, "old": "fk one", "by_name": False, "steps": ["S1  begin", "S2  end"]},
            {"verb": "two", "does": "second", "old": "fk two", "by_name": True}]},
        {"id": "b", "title": "B", "ask": "How?", "commands": [{"verb": "z", "does": "last", "old": "fk z", "by_name": False}]}]}
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="utf-8"))
    lines = harness.screen(tree).splitlines()
    assert lines[0] == "fk x   X" and lines[1] == "├── a: A. Why?" and lines[2].startswith("│   ├── one") and lines[2].endswith(" ...")
    assert lines[3:] == ["│   └── fk two  second", "└── b: B. How?", "    └── z  last"]
    whole = harness.screen(tree, whole=True)
    assert " ..." not in whole and "│   │   ├── S1  begin" in whole and "│   │   └── S2  end" in whole
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="ascii"))       # an old console
    assert harness.screen(tree).isascii()


def test_the_door_shows_a_branch_runs_a_word_and_only_shows_a_changing_one(capsys):
    ran, own = [], []

    def door(*words):
        return harness.door("github", list(words), own=lambda a: own.append(a) or 7, run=lambda a: ran.append(a) or 5)
    assert door("admin") == 0
    out = capsys.readouterr().out
    assert "admin: Administration" in out and "merging:" not in out
    assert door("refusals", "--at", "2026-12-22", "--json") == 5 and ran == [["kpi", "refusals", "--at", "2026-12-22", "--json"]]
    assert door("explain", "team", "for", "me") == 7 and own == [["explain", "team", "for", "me"]]
    assert door("push") == 0 and door("train") == 0 and len(ran) == 1
    assert "NEXT: fk push" in capsys.readouterr().out


def test_a_door_keeps_its_old_verbs_in_the_command_list_and_takes_any_word():
    from fieldkit.autopilot.toolrouter import unknown_verb_refusal
    from fieldkit.core import cmdtree
    assert {"audit", "apply", "undo"} <= set(cmdtree.tree()["v"]["github"]["c"])
    for words in ("refusals --at 2026-12-22", "admin", "why is it red", "plan full-speed-ahead"):
        assert not unknown_verb_refusal(f"python -m fieldkit github {words}"), words


def test_plain_words_find_the_command(capsys):
    assert harness.door("github", ["why", "is", "the", "test", "red"]) == 0
    assert capsys.readouterr().out.startswith("fk github log ")
    assert harness.door("github", ["refusal"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "NEXT: fk github refusals"
    assert harness.door("github", ["xyzzy"]) == 3


def test_a_project_is_a_tree_with_its_cookbook_steps(capsys):
    assert harness.main(["kernel", "cookbook"]) == 0
    out = capsys.readouterr().out
    assert "fk step debian-kernel build" in out and "B1  " in out
    assert harness.main(["firfox"]) == 2 and capsys.readouterr().out.endswith("NEXT: fk tree firefox\n")
    assert harness.main(["--json"]) == 0
    assert {"github", "session", "firefox", "opencode", "icons", "screens"} <= {t["id"] for t in json.loads(capsys.readouterr().out)}


def test_the_trees_show_which_product_calls_which_shared_step(capsys):
    assert harness.door("github", ["shared"]) == 0
    out = " ".join(capsys.readouterr().out.replace("│", " ").replace("|", " ").split())
    assert "github/merge" in out and "Called by: fieldkit, firefox, kernel, opencode, tpfancontrol, web" in out
    assert out.endswith("NEXT: fk step debian-kernel change")
    assert harness.main(["firefox", "cookbook"]) == 0
    assert "C4  [github/merge]  Push the branch" in capsys.readouterr().out


def test_the_session_door_opens_with_the_tree(capsys):
    assert session_cli.main([]) == 0
    assert "money: Cost" in capsys.readouterr().out
    assert session_cli.main(["money"]) == 0
    assert "steer:" not in capsys.readouterr().out
