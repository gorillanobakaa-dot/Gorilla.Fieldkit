"""P41b: one write door for every cookbook. A change keeps the file's comments, and nothing unsound, copied, unproven
or personal is ever written."""
import datetime
import shutil

import pytest

from fieldkit.cookbook import cli, door, registry, schema, steps

PR = "https://github.com/o/r/pull/1"
STEP = {"id": "Z1", "does": "List the recipes.", "run": "fieldkit emerge list --json", "check": "fieldkit emerge list",
        "enforced_by": ["gate:emerge-stages"]}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COOKBOOK_STATE", str(tmp_path / "state"))
    shutil.copytree(registry.PROJECTS, tmp_path / "projects")
    return tmp_path / "projects"


def text(root, project="fieldkit"):
    return steps.path_of(project, root).read_text(encoding="utf-8")


def comments(t):
    return [x for x in t.splitlines() if x.lstrip().startswith("#")]


@pytest.mark.parametrize("project", sorted(p.parent.name for p in registry.PROJECTS.glob("*/cookbook.yaml")))
def test_a_step_is_added_to_every_real_cookbook_and_nothing_else_changes(root, project):
    old, before = schema.load(steps.path_of(project, root)), text(root, project)
    pid = old["procedures"][0]["id"]
    door.add(project, pid, STEP, PR, root=root)
    new = schema.load(steps.path_of(project, root))
    a, b = old["procedures"][0]["steps"], new["procedures"][0]["steps"]
    assert [s["id"] for s in b] == [s["id"] for s in a] + ["Z1"] and b[-2]["next"] == "Z1" and b[-1]["next"] is None
    assert b[-1]["systems"] == a[-1]["systems"]
    assert new["procedures"][1:] == old["procedures"][1:] and comments(text(root, project)) == comments(before)
    assert new["procedures"][0]["proven"]["evidence"] == PR


def test_a_step_goes_between_two_others(root):
    door.add("fieldkit", "change", STEP, PR, after="C2", root=root)
    s = {x["id"]: x["next"] for x in schema.procedure(steps.load("fieldkit", root), "change")["steps"]}
    assert (s["C2"], s["Z1"], s["C3"]) == ("Z1", "C3", "C4")


def test_a_new_procedure_brings_its_own_value(root):
    door.add("fieldkit", "look", dict(STEP, run="fieldkit emerge plan {thing}"), PR, title="Look: at it",
             params={"thing": "a recipe"}, root=root)
    d = steps.load("fieldkit", root)
    assert schema.procedure(d, "look")["title"] == "Look: at it" and d["params"]["thing"] == "a recipe"
    assert steps.view("fieldkit", "look", {"thing": "x"}, root)["run"] == "fieldkit emerge plan x"
    door.update("fieldkit", "look", PR, "Z1", {"run": "fieldkit emerge list --json"}, root=root)
    assert "thing" not in steps.load("fieldkit", root)["params"]        # nothing uses it any more


@pytest.mark.parametrize("change,needle", [
    (dict(run="fieldkit no-such-command"), "unknown verb"),
    (dict(run="curl x"), "programs does not declare"),
    (dict(enforced_by=["gate:nobody"]), "not in cookbook/enforcement.yaml"),
    (dict(run="fieldkit testcost staged", check="fieldkit testcost staged"), "run and check the same"),
    (dict(does="Write to somebody.real" + "@" + "somecompany.com."), "nothing personal"),
])
def test_an_unsound_step_is_refused_and_the_file_stays(root, change, needle):
    before = text(root)
    with pytest.raises(door.Refused, match=needle):
        door.add("fieldkit", "change", dict(STEP, **change), PR, root=root)
    assert text(root) == before


def test_words_are_not_evidence(root):
    with pytest.raises(door.Refused, match="--evidence"):
        door.update("fieldkit", "change", "it works, trust me", root=root)


def test_a_retired_procedure_is_readable_and_refused(root):
    door.deprecate("fieldkit", "change", "the train does it", use="job", root=root)
    with pytest.raises(steps.CookbookError, match="the train does it .use job."):
        steps.view("fieldkit", "change", root=root)
    assert "Do not use it any more: the train does it" in schema.text(steps.load("fieldkit", root))
    with pytest.raises(door.Refused, match="in use"):
        door.deprecate("fieldkit", "job", "old", use="change", root=root)


def test_stale_names_what_nobody_proved(root):
    day = datetime.date(2026, 12, 23)
    p = lambda **k: dict({"id": "p"}, **k)
    rows = door.stale({"a": {"procedures": [p()]}, "b": {"procedures": [p(proven={"date": "2026-12-01"})]},
                       "c": {"procedures": [p(proven={"date": "2026-01-01"})]}, "d": {"procedures": [p(deprecated="x")]}},
                      90, day)
    assert [(r["project"], r["why"]) for r in rows] == [("a", "no proof recorded"), ("c", "last proved 356 days ago")]


def test_the_command_writes_and_says_what_is_next(root, monkeypatch, capsys):
    monkeypatch.setattr(registry, "PROJECTS", root)
    assert cli.main(["add", "fieldkit", "change", "--step", "Z1", "--does", STEP["does"], "--run", STEP["run"], "--check",
                     STEP["check"], "--enforced-by", "none: a person at a screen", "--evidence", PR]) == 0
    assert "NEXT: fieldkit cookbook check" in capsys.readouterr().out and "Z1" in text(root)
    assert cli.main(["update", "fieldkit", "change", "--evidence", "trust me"]) == 2
    assert cli.main(["stale", "fieldkit"]) == 3
    assert "fieldkit change" not in capsys.readouterr().out       # proved a moment ago
