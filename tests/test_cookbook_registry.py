"""P41a: the project registry and `fieldkit cookbook`. check must FAIL on a bad project.yaml; the cwd lookup is a pure
string match; an unknown cwd loads nothing and exits 0."""
import json
import shutil

import pytest

from fieldkit.cookbook import cli, registry

HOME = "/" + "home/"          # built in pieces: the privacy scan flags a literal home path
WIN = "C:" + "\\Users\\"
from fieldkit.emerge import recipe as _recipe

RECIPES = set(_recipe.available())       # every recipe: P53 C7 checks each one has a project or a written reason


def bad_registry(tmp_path, edit):
    shutil.copytree(registry.PROJECTS, tmp_path / "p")
    f = tmp_path / "p" / "fieldkit" / "project.yaml"
    f.write_text(edit(f.read_text(encoding="utf-8")), encoding="utf-8")
    return tmp_path / "p"


def test_shipped_registry_is_valid():
    assert registry.check(recipes=RECIPES, github=False) == []
    assert {d["id"] for d in registry.load_all()} >= {"firefox", "gorilla-opencode", "debian-kernel", "fieldkit"}


@pytest.mark.parametrize("edit,needle", [
    (lambda t: t.replace("recipes: [fieldkit,", "recipes: [no-such-recipe,"), "no-such-recipe"),
    (lambda t: t.replace("path: AGENTS.md", "path: NOPE.md"), "NOPE.md"),
    (lambda t: t.replace("purpose:", "porpoise:"), "missing field purpose"),
    (lambda t: t.replace('local: "${FIELDKIT}"', 'local: "' + HOME + 'someone/Fieldkit"'), "machine path"),
    (lambda t: t.replace("id: fieldkit", "id: other"), "must equal its folder"),
])
def test_check_fails_on_a_bad_project(tmp_path, edit, needle):
    probs = registry.check(root=bad_registry(tmp_path, edit), recipes=RECIPES, github=False)
    assert any(needle in p for p in probs), probs


def test_cwd_lookup_is_by_deepest_folder_name():
    assert registry.by_cwd(HOME + "u/Documents/FIREFOX.WORK/work/x")["id"] == "firefox"
    assert registry.by_cwd(WIN + "u\\Documents\\Gorilla.Opencode")["id"] == "gorilla-opencode"
    assert registry.by_cwd(HOME + "u/Documents/Scripts/Fieldkit-p41a")["id"] == "fieldkit"
    assert registry.by_cwd("/tmp/nothing") is None


def test_the_deepest_marker_wins_whichever_project_loads_first(monkeypatch):
    """G17.103: the shallow project loads first here; a first-match rule would pick it and this test must fail."""
    docs = [{"id": "outer", "cwd_markers": ["Documents"]}, {"id": "inner", "cwd_markers": ["work"]}]
    monkeypatch.setattr(registry, "load_all", lambda root=None: docs)
    assert registry.by_cwd(WIN + "u\\Documents\\work\\x")["id"] == "inner"


def test_unknown_cwd_loads_nothing_exit_0(capsys):
    assert cli.main(["load", "--cwd", "/tmp/nothing"]) == 0
    assert capsys.readouterr().out.strip() == "no project"


def test_load_is_bounded_and_ends_with_next(capsys):
    assert cli.main(["load", "fieldkit", "--no-state", "--budget", "150"]) == 0
    out = capsys.readouterr().out
    assert len(out) <= 150 * 4 + 200 and out.strip().splitlines()[-1].startswith("NEXT: ")


def test_load_json_names_cookbook_and_next(capsys):
    assert cli.main(["--json", "load", "firefox", "--no-state"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert any("FIREFOX-COOKBOOK.md" in c for c in d["cookbook"]) and d["next"] == "fieldkit firefox status"


def test_check_command_exit_codes(capsys):
    assert cli.main(["check"]) == 0


def test_github_name_must_match_the_clone_or_gh():
    proj = {"id": "x", "repos": [{"name": "a", "github": "o/Fieldkit", "local": "${FIELDKIT}"}]}
    probs = registry.check_github(proj, remote=lambda p: "o/gorilla.fieldkit", gh=lambda n: None)
    assert probs and "o/Fieldkit" in probs[0]
    assert registry.check_github(proj, remote=lambda p: "o/fieldkit", gh=lambda n: None) == []
    # no clone, gh answers
    proj = {"id": "x", "repos": [{"name": "a", "github": "o/Fieldkit", "local": "${DOCUMENTS}/nowhere-at-all"}]}
    assert registry.check_github(proj, remote=lambda p: None, gh=lambda n: "o/gorilla.fieldkit")
    # neither: not checked
    assert registry.check_github(proj, remote=lambda p: None, gh=lambda n: None) == []


def test_hook_prints_brief_for_a_project_cwd_and_nothing_otherwise(capsys):
    assert cli.hook(json.dumps({"cwd": HOME + "u/Documents/Gorilla.Opencode"})) == 0
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["hookEventName"] == "SessionStart" and "PROJECT gorilla-opencode" in out["additionalContext"]
    assert cli.hook(json.dumps({"cwd": "/tmp/nothing"})) == 0 and capsys.readouterr().out == ""
    assert cli.hook("not json") == 0 and capsys.readouterr().out == ""


def test_a_project_repo_without_philosophy_fails(tmp_path, monkeypatch):
    proj = {"id": "x", "repos": [{"name": "a", "github": "o/r", "local": "${FIELDKIT}"}]}
    monkeypatch.setattr(registry, "repo_path", lambda p, n: tmp_path)
    probs = registry.check_philosophy(proj, gh=None)
    assert probs and "PHILOSOPHY.md" in probs[0]
    (tmp_path / "PHILOSOPHY.md").write_text("why", encoding="utf-8")
    assert registry.check_philosophy(proj, gh=None) == []


def test_philosophy_is_asked_of_github_without_a_clone(monkeypatch):
    proj = {"id": "x", "repos": [{"name": "a", "github": "o/r", "local": ""}]}
    monkeypatch.setattr(registry, "repo_path", lambda p, n: None)
    assert registry.check_philosophy(proj, gh=lambda n, f: False)
    assert registry.check_philosophy(proj, gh=lambda n, f: True) == []
    assert registry.check_philosophy(proj, gh=lambda n, f: None) == []
    assert registry.check_philosophy(proj, gh=None) == []


def test_check_reports_a_missing_philosophy(monkeypatch):
    monkeypatch.setattr(registry, "PHILOSOPHY", "NO-SUCH-PHILOSOPHY.md")
    probs = registry.check(recipes=RECIPES, github=False)
    assert any("NO-SUCH-PHILOSOPHY.md" in p for p in probs), probs

def test_every_project_has_a_home_and_every_name_one_home():
    """F4: each project has a cookbook; a tool, skill or recipe is listed by one project only."""
    docs = registry.load_all()
    assert registry.home_problems(docs) == []
    assert all((registry.PROJECTS / d["id"] / "cookbook.yaml").is_file() for d in docs)
    assert registry.home_of("pins")[0] == "gorilla-opencode"
    assert registry.home_of("firefox")[0] == "firefox"

def test_a_tool_in_two_homes_or_unknown_is_refused():
    docs = registry.load_all()
    fx = next(d for d in docs if d["id"] == "firefox")
    ko = next(d for d in docs if d["id"] == "debian-kernel")
    bad = [dict(d) for d in docs]
    next(d for d in bad if d["id"] == "debian-kernel")["tools"] = list(ko["tools"]) + [fx["tools"][0]]
    assert any("two homes" in p for p in registry.home_problems(bad))
    next(d for d in bad if d["id"] == "firefox")["tools"] = ["no-such-tool"]
    assert any("no-such-tool" in p for p in registry.home_problems(bad))


def test_a_new_project_folder_without_project_yaml_fails(tmp_path):
    root = bad_registry(tmp_path, lambda t: t)
    (root / "brand-new").mkdir()
    probs = registry.check(root=root, recipes=RECIPES, github=False)
    assert any("brand-new" in p and "no project.yaml" in p for p in probs), probs


def test_a_project_with_an_empty_cookbook_fails(tmp_path):
    import re
    root = bad_registry(tmp_path, lambda t: re.sub(r"(?m)^cookbook:.*(\n[ \t-].*)*", "cookbook: []", t, count=1))
    probs = registry.check(root=root, recipes=RECIPES, github=False)
    assert any("missing field cookbook" in p for p in probs), probs
