"""Plan P53 Stage C, rows C1-C5: one cookbook form for every project, walked one step at a time, checked in CI.

C1 the schema refuses a step with no command or no check; C2 a failing check stops the procedure; C3 `cookbook check`
refuses an entry that is missing, not in git, or in a repository with no public address; C4/C5 every command the
Gorilla OpenCode and kernel cookbooks name exists."""
import copy
import json
import shutil

import pytest

from fieldkit.cookbook import cli, registry, schema, steps

from fieldkit.emerge import recipe as _recipe

RECIPES = set(_recipe.available())


def good():
    return {"schema": 1, "project": "demo", "params": {"v": "a version"}, "programs": {"git": "Git"},
            "procedures": [{"id": "p", "title": "A procedure", "steps": [
                {"id": "A", "does": "Do the first thing.", "run": "git fetch", "check": "git rev-parse v{v}",
                 "systems": ["linux"], "next": "B", "enforced_by": ["gap:G15.4"]},
                {"id": "B", "does": "Do the second thing.", "run": "fieldkit emerge list", "check": "fieldkit emerge list",
                 "systems": ["linux", "windows"], "next": None, "enforced_by": ["gate:emerge-stages"]}]}]}


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COOKBOOK_STATE", str(tmp_path / "state"))
    root = tmp_path / "projects"
    (root / "demo").mkdir(parents=True)
    (root / "demo" / "cookbook.yaml").write_text(json.dumps(good()), encoding="utf-8")
    return root


# ---- C1: the one form ------------------------------------------------------------------------------------------------
def test_a_sound_cookbook_has_no_problem():
    assert schema.problems(good(), "demo", commands=True) == []


@pytest.mark.parametrize("edit,needle", [
    (lambda d: d["procedures"][0]["steps"][0].pop("run"), "missing run"),
    (lambda d: d["procedures"][0]["steps"][0].pop("check"), "missing check"),
    (lambda d: d["procedures"][0]["steps"][0].update(check="  "), "check must be one command"),
    (lambda d: d["procedures"][0]["steps"][0].update(run="git a\ngit b"), "run must be one command on one line"),
    (lambda d: d["procedures"][0]["steps"][0].pop("next"), "missing next"),
    (lambda d: d["procedures"][0]["steps"][0].update(does="One. Two things."), "one sentence"),
    (lambda d: d["procedures"][0]["steps"][0].update(systems=["beos"]), "unknown system beos"),
    (lambda d: d["procedures"][0]["steps"][0].update(gate="S1"), "unknown field gate"),
    (lambda d: d["procedures"][0]["steps"][1].update(next="A"), "loop back to A"),
    (lambda d: d["procedures"][0]["steps"][0].update(next=None), "B: not reached"),
    (lambda d: d["procedures"][0]["steps"][0].update(next="Z"), "next 'Z' is not a step"),
    (lambda d: d["procedures"][0]["steps"][0].update(run="git fetch {tag}"), "{tag}, which params does not declare"),
    (lambda d: d["procedures"][0]["steps"][0].update(run="make all"), "'make', which programs does not declare"),
    (lambda d: d["params"].update(unused="x"), "unused is declared but no step uses it"),
    (lambda d: d.update(project="other"), "must equal its folder name"),
    (lambda d: d.update(procedures=[]), "procedures must be a non-empty list"),
])
def test_the_schema_refuses_a_bad_step(edit, needle):
    d = copy.deepcopy(good())
    edit(d)
    probs = schema.problems(d, "demo")
    assert any(needle in p for p in probs), probs


def test_a_fieldkit_command_that_does_not_exist_is_refused():
    d = good()
    d["procedures"][0]["steps"][1]["check"] = "fieldkit emerg list"
    assert schema.problems(d, "demo") == []                          # the form alone does not judge commands
    probs = schema.problems(d, "demo", commands=True)
    assert any("unknown verb 'emerg'" in p for p in probs), probs


def test_program_reads_the_long_fieldkit_forms():
    assert schema.program("python -m fieldkit emerge list") == "fieldkit"
    assert schema.program("fieldkit ship status") == "fieldkit"
    assert schema.program("fk review") == "fk"                       # a short name is for people, not a cookbook
    assert schema.program("go test ./...") == "go"


def test_text_for_people_is_generated_from_every_step():
    t = schema.text(good(), "Demo")
    for s in good()["procedures"][0]["steps"]:
        assert s["does"] in t and s["run"] in t and s["check"] in t
    assert "fieldkit cookbook next demo p" in t and "Change the YAML" in t


# ---- C2: next and done -------------------------------------------------------------------------------------------------
def test_next_starts_at_the_first_step_and_fills_the_values(state):
    v = steps.view("demo", "p", root=state)
    assert v["step"] == "A" and v["missing"] == {"v": "a version"} and v["check"] == "git rev-parse v{v}"
    v = steps.view("demo", "p", {"v": "1.2"}, root=state)
    assert v["check"] == "git rev-parse v1.2" and v["missing"] == {}
    assert steps.view("demo", "p", root=state)["values"] == {"v": "1.2"}      # kept in the journal


def test_a_failing_check_stops_the_procedure(state):
    ran = []
    r = steps.done("demo", "p", given={"v": "1"}, root=state, runner=lambda c, **k: ran.append(c) or (1, "boom"))
    assert not r["ok"] and r["after"] is None and r["rc"] == 1 and ran == ["git rev-parse v1"]
    v = steps.view("demo", "p", root=state)
    assert v["step"] == "A" and "boom" in v["failed"]                # still at A: no next step


def test_a_passing_check_moves_to_the_next_step_and_the_last_finishes(state):
    ok = lambda c, **k: (0, "fine")                                  # noqa: E731
    r = steps.done("demo", "p", given={"v": "1"}, root=state, runner=ok)
    assert r["ok"] and r["done_step"] == "A" and r["step"] == "B"
    r = steps.done("demo", "p", root=state, runner=ok)
    assert r["ok"] and r["finished"] and r["next"] is None
    assert steps.done("demo", "p", root=state, runner=lambda c, **k: pytest.fail("ran again"))["finished"]
    steps.reset("demo", "p", root=state)
    assert steps.view("demo", "p", root=state)["step"] == "A"


def test_done_refuses_a_missing_value_and_the_wrong_step(state):
    with pytest.raises(steps.CookbookError, match="--set v="):
        steps.done("demo", "p", root=state, runner=lambda c, **k: pytest.fail("ran"))
    with pytest.raises(steps.CookbookError, match="not B"):
        steps.done("demo", "p", "B", {"v": "1"}, root=state, runner=lambda c, **k: pytest.fail("ran"))
    with pytest.raises(steps.CookbookError, match="no procedure nope"):
        steps.view("demo", "nope", root=state)
    with pytest.raises(steps.CookbookError, match="no cookbook for ghost"):
        steps.view("ghost", "p", root=state)


@pytest.mark.parametrize("lang,word", [("en", "Needs"), ("es", "Falta"), ("it", "Manca"), ("pt", "Falta"), ("ro", "Lipsește")])
def test_a_step_that_misses_a_value_names_it_in_every_language(state, lang, word):
    """2026-12-24: `fk step fieldkit change` crashed here: the word `key` was given twice."""
    said = cli._say(steps.view("demo", "p", root=state), "demo", "p", lang)
    assert any(f"{word} --set v=...: a version" in line for line in said)


def test_the_command_exits_3_on_a_failing_check_and_prints_no_next_step(state, monkeypatch, capsys):
    monkeypatch.setattr(steps.registry, "PROJECTS", state)
    monkeypatch.setattr(steps, "run_check", lambda c, **k: (2, "nope"))
    assert cli.main(["done", "demo", "p", "--set", "v=9"]) == 3
    out = capsys.readouterr().out
    assert "FAILED" in out and "no next step" in out and "step 2" not in out
    assert cli.main(["next", "demo", "p", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["step"] == "A"


def test_a_real_check_runs_and_its_exit_code_decides(state):
    rc, _ = steps.run_check("git --version")
    assert rc == 0
    rc, _ = steps.run_check("git no-such-subcommand-here")
    assert rc != 0


# ---- C3: the entries -------------------------------------------------------------------------------------------------
def proj(entry, github="o/r"):
    return {"id": "x", "repos": [{"name": "r", "github": github, "local": "${FIELDKIT}"}], "cookbook": [entry]}


def test_an_entry_in_a_repo_with_no_public_address_is_refused():
    probs = registry.entry_problems(proj({"repo": "r", "path": "AGENTS.md"}, github=None), "x", {"r"})
    assert any("no public address" in p for p in probs), probs


def test_a_missing_entry_is_refused():
    probs = registry.entry_problems(proj({"repo": "r", "path": "NO-SUCH-FILE.md"}), "x", {"r"})
    assert any("does not exist" in p for p in probs), probs


def test_an_entry_not_in_git_is_refused(monkeypatch):
    monkeypatch.setattr(registry, "tracked", lambda base, rel: False)
    probs = registry.entry_problems(proj({"repo": "r", "path": "AGENTS.md"}), "x", {"r"})
    assert any("not in git" in p for p in probs), probs
    monkeypatch.setattr(registry, "tracked", lambda base, rel: True)
    assert registry.entry_problems(proj({"repo": "r", "path": "AGENTS.md"}), "x", {"r"}) == []


def test_tracked_asks_git(tmp_path):
    """In a throwaway repository, never in the real checkout: a stray file written into projects/ there made the
    copytree of projects/ in the tests running beside this one fail (main red, 2026-12-12)."""
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, capture_output=True)
    (tmp_path / "projects").mkdir()
    (tmp_path / "kept.md").write_text("x", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "kept.md"], check=True, capture_output=True)
    assert registry.tracked(tmp_path, "kept.md") is True
    (tmp_path / "projects" / "stray-not-in-git.tmp").write_text("x", encoding="utf-8")
    assert registry.tracked(tmp_path, "projects/stray-not-in-git.tmp") is False


def test_a_cookbook_file_must_be_valid_and_listed(tmp_path):
    shutil.copytree(registry.PROJECTS, tmp_path / "p")
    book = tmp_path / "p" / "debian-kernel" / "cookbook.yaml"
    book.write_text(book.read_text(encoding="utf-8").replace("check: \"test -e /boot/vmlinuz-{kver}\", ", ""),
                    encoding="utf-8")
    rec = tmp_path / "p" / "debian-kernel" / "project.yaml"
    rec.write_text("\n".join(x for x in rec.read_text(encoding="utf-8").splitlines() if "cookbook.yaml" not in x),
                   encoding="utf-8")
    probs = registry.check(root=tmp_path / "p", recipes=RECIPES, github=False)
    assert any("install/I1: missing check" in p for p in probs), probs
    assert any("must list projects/debian-kernel/cookbook.yaml" in p for p in probs), probs


# ---- C4 / C5: the shipped cookbooks ------------------------------------------------------------------------------------
@pytest.mark.parametrize("pid,procs", [
    ("gorilla-opencode", {"new-feature", "new-tool", "new-model", "upstream-version", "move-patches", "release"}),
    ("debian-kernel", {"new-version", "move-patches", "build", "install", "roll-back"}),
])
def test_the_project_cookbooks_name_only_real_commands(pid, procs):
    d = schema.load(registry.PROJECTS / pid / "cookbook.yaml")
    assert schema.problems(d, pid, commands=True) == []
    assert {p["id"] for p in d["procedures"]} >= procs
    rec = registry.get(pid)
    assert any(c["path"] == f"projects/{pid}/cookbook.yaml" for c in rec["cookbook"])


def test_the_kernel_runs_on_linux_only():
    d = schema.load(registry.PROJECTS / "debian-kernel" / "cookbook.yaml")
    assert {x for p in d["procedures"] for s in p["steps"] for x in s["systems"]} == {"linux"}


# ---- C6: Firefox in the shared form -------------------------------------------------------------------------------------
def test_firefox_reads_its_steps_from_the_shared_cookbook():
    from fieldkit.core import concepts
    from fieldkit.firefox import handover
    shared = schema.load(registry.PROJECTS / "firefox" / "cookbook.yaml")
    assert schema.problems(shared, "firefox", commands=True) == []
    steps_ = schema.procedure(shared, "release")["steps"]
    cb = handover.cookbook()
    assert [s["id"] for s in cb["steps"]] == [s["id"] for s in steps_]
    assert [s["gate"] for s in cb["steps"]] == [s["check"] for s in steps_]
    assert {s["system"] for s in cb["steps"]} >= set(concepts.PLATFORMS)
    assert [s["id"] for s in cb["steps"] if s["id"].startswith("S")] == [f"S{i}" for i in range(10)]
    assert "steps" not in __import__("yaml").safe_load(
        (registry.ROOT / "fieldkit" / "firefox" / "cookbook.yaml").read_text(encoding="utf-8"))   # one place only


# ---- C7 / C8: every project and every recipe ------------------------------------------------------------------------------
WITHOUT_PROJECT = {"apple-superdrive-enabler", "black-gorilla-theme", "code-review-toolkit", "dual-track-doc-generator",
                   "gorilla-hdmi-harness", "gorilla-portable-network-hub", "gorilla-size", "gorillanobakaa-dot", "gui-probe",
                   "model-eval", "pfind", "respect-your-llms", "resvg", "searchfox-tools", "sensors-gorilla", "speaker-loudness-fix",
                   "windows-11-tweaks"}


def test_every_recipe_has_a_project_with_a_cookbook_or_a_reason():
    docs = registry.load_all()
    assert {"fieldkit", "gorilla-web", "gorilla-tpfancontrol"} <= {d["id"] for d in docs}
    assert registry.recipe_problems(docs, RECIPES, registry.PROJECTS) == []
    for d in docs:
        assert (registry.PROJECTS / d["id"] / "cookbook.yaml").is_file(), d["id"]


def test_the_list_of_recipes_without_a_project_does_not_grow():
    import yaml
    why = yaml.safe_load((registry.PROJECTS / "recipes.yaml").read_text(encoding="utf-8"))["without_project"]
    assert set(why) <= WITHOUT_PROJECT, "a new recipe gets a project (`fieldkit cookbook new ID`), not a reason"


def test_a_new_recipe_without_a_cookbook_is_refused():
    probs = registry.recipe_problems(registry.load_all(), RECIPES | {"brand-new-thing"}, registry.PROJECTS)
    assert any("recipe brand-new-thing has no project" in p for p in probs), probs


def test_a_project_without_a_cookbook_is_refused(tmp_path):
    shutil.copytree(registry.PROJECTS, tmp_path / "p")
    (tmp_path / "p" / "gorilla-web" / "cookbook.yaml").unlink()
    probs = registry.check(root=tmp_path / "p", recipes=RECIPES, github=False)
    assert any("gorilla-web: no cookbook.yaml" in p for p in probs), probs


def test_cookbook_new_writes_a_skeleton_that_passes_the_check(tmp_path):
    from fieldkit.cookbook import skeleton
    shutil.copytree(registry.PROJECTS, tmp_path / "p")
    folder = skeleton.new("brand-new", "Brand New", "a test project", "o/brand-new", "pfind", root=tmp_path / "p")
    assert (folder / "project.yaml").is_file() and (folder / "cookbook.yaml").is_file()
    assert schema.problems(schema.load(folder / "cookbook.yaml"), "brand-new", commands=True) == []
    probs = registry.check(root=tmp_path / "p", recipes=RECIPES, github=False)
    # its files are in the copy, not in this checkout's git, so only "does not exist" in the real repo may show
    assert not [p for p in probs if p.startswith("brand-new") and "does not exist in repo fieldkit" not in p], probs
    with pytest.raises(ValueError, match="already exists"):
        skeleton.new("brand-new", "B", "p", "o/r", "pfind", root=tmp_path / "p")
    with pytest.raises(ValueError, match="OWNER/REPOSITORY"):
        skeleton.new("other", "B", "p", "no-slash", "pfind", root=tmp_path / "p")
    with pytest.raises(ValueError, match="platforms-why"):
        skeleton.new("other", "B", "p", "o/r", "pfind", platforms=["linux"], root=tmp_path / "p")


@pytest.mark.parametrize("argv", [["list", "--json"], ["--json", "list"], ["check", "--json"]])
def test_json_is_taken_before_or_after_the_verb(argv, capsys):
    # PR 1054: the clean-install e2e runs `cookbook list --json`; the parser took --json only before the verb (exit 2)
    rc = cli.main(argv)
    out = capsys.readouterr().out
    assert rc in (0, 3)
    json.JSONDecoder().raw_decode(out.lstrip())


def test_no_cookbook_has_a_bare_capital_word_where_a_value_goes():
    """release.placeholder-check: `ci-wait PR` could not be filled by --set and stopped a release."""
    import glob
    bad = [p for f in glob.glob("projects/*/cookbook.yaml") for p in schema.problems(schema.load(f)) if "bare word" in p]
    assert not bad, bad


def test_a_bare_capital_word_in_a_step_is_refused():
    d = good()
    d["procedures"][0]["steps"][0]["check"] = "fieldkit ship ci-wait PR"
    assert any("bare word 'PR'" in p for p in schema.problems(d))


def test_a_command_with_too_many_arguments_is_refused():
    """G17.21: `fieldkit installed check gorilla-opencode` took an argument the command does not have."""
    d = good()
    d["procedures"][0]["steps"][1]["check"] = "fieldkit installed check gorilla-opencode"
    probs = schema.problems(d, "demo", commands=True)
    assert any("takes at most 0 argument" in p for p in probs), probs
    d["procedures"][0]["steps"][1]["check"] = "fieldkit installed check"
    assert schema.problems(d, "demo", commands=True) == []


def test_cookbook_file_names_in_dist_carry_no_stray_v():
    """G17.19: asset names are gorilla-opencode-{v}-..., never gorilla-opencode-v{v}-... (the tag has the v, the file not)."""
    text = (registry.PROJECTS / "gorilla-opencode" / "cookbook.yaml").read_text(encoding="utf-8")
    assert "{dist}/gorilla-opencode-v{v}" not in text


def test_one_journal_for_every_checkout(tmp_path, monkeypatch):
    from fieldkit.cookbook import pending
    from fieldkit.core import settings
    monkeypatch.delenv("FIELDKIT_COOKBOOK_STATE", raising=False)
    monkeypatch.delenv("FIELDKIT_PENDING_DEVICES", raising=False)
    monkeypatch.setattr(settings, "state_root", lambda root=None: tmp_path)
    assert steps.state_dir() == tmp_path / "state" / "cookbook"
    assert pending.folder() == tmp_path / "state" / "pending-devices"
