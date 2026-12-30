"""fieldkit integration: every surface rule can fail, the clean fixture passes, --changed looks only at the diff."""
import json
import subprocess
import sys

import pytest

from fieldkit import cli
from fieldkit.integration import cli as icli, core, selftest

RULES = core.load_rules()
CASES = [(k, ct, r["id"]) for k, cfg in RULES.items() for ct, cap in cfg["capabilities"].items() for r in cap["surfaces"]]


@pytest.mark.parametrize("kind,ctype,rid", CASES)
def test_each_surface_omission_is_named_and_the_clean_fixture_passes(tmp_path, kind, ctype, rid):
    clean = tmp_path / "clean"
    clean.mkdir()
    selftest.build(clean, kind)
    assert core.run_check(clean, strict=True)["ok"], core.run_check(clean, strict=True)["gaps"]
    d = tmp_path / "omit"
    d.mkdir()
    selftest.build(d, kind, (ctype, rid))
    r = core.run_check(d, strict=True)
    rule = next(x for x in RULES[kind]["capabilities"][ctype]["surfaces"] if x["id"] == rid)
    want = "*" if rule.get("scope") == "kind" else selftest.PRIMARY[kind][ctype]
    assert any(g["surface"] == rid and g["capability"] == want for g in r["gaps"])
    assert not r["ok"]


def test_every_rule_has_a_surface_number_a_reason_and_a_known_type():
    for kind, ctype, rid in CASES:
        rule = next(x for x in RULES[kind]["capabilities"][ctype]["surfaces"] if x["id"] == rid)
        assert rid[0] in "12345678" and rule.get("what") and rule["type"] in (
            "word_in", "exists", "manifest", "systems", "block", "kind_has", "card_field", "card_path", "card_test",
            "card_platforms", "card_e2e", "package_card", "hotpath_compiled", "card_rationale", "card_undo", "card_only",
            "card_cli", "card_tui", "card_agents", "card_person")


@pytest.mark.parametrize("kind", ["opencode", "fieldkit"])
def test_self_test_exits_0(kind, capsys):
    assert icli.main(["self-test", "--kind", kind]) == 0
    out = capsys.readouterr().out
    assert "MISSED" not in out and out.rstrip().splitlines()[-1].startswith("NEXT:")


def test_check_exit_codes_lines_and_json(tmp_path, capsys):
    selftest.build(tmp_path, "opencode", ("helper", "2-howto"))
    assert icli.main(["check", "--repo", str(tmp_path)]) == 3
    out = capsys.readouterr().out
    assert "GAP helper:alphahelper [2-howto]" in out and "-> fix internal/howto/cards/alphahelper.md" in out
    assert out.rstrip().splitlines()[-1].startswith("NEXT:")
    assert icli.main(["check", "--repo", str(tmp_path), "--json"]) == 3
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False and data["gaps"][0]["surface"] == "2-howto" and data["next"]
    assert icli.main(["check", "--repo", str(tmp_path / "nope")]) == 2
    (tmp_path / "empty").mkdir()
    assert icli.main(["check", "--repo", str(tmp_path / "empty")]) == 2


def test_clean_fixture_exits_0(tmp_path):
    selftest.build(tmp_path, "fieldkit")
    assert icli.main(["check", "--repo", str(tmp_path)]) == 0


def _git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                   capture_output=True)


def test_changed_checks_only_what_the_diff_adds(tmp_path):
    selftest.build(tmp_path, "opencode")
    (tmp_path / "internal/howto/cards/alphahelper.md").unlink()        # an OLD gap, not in the diff
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    assert core.run_check(tmp_path, "HEAD")["checked"] == []
    assert not core.run_check(tmp_path)["ok"]                          # the whole-repo check sees the old gap
    sums = tmp_path / "internal/toolbox/SHA256SUMS"
    with open(sums, "a", encoding="utf-8", newline="\n") as f:
        f.write(f"{'1' * 64}  windows-amd64/newhelper.exe\n")
    r = core.run_check(tmp_path, "HEAD")
    assert r["checked"] == ["helper:newhelper"]
    assert {g["capability"] for g in r["gaps"]} >= {"newhelper"} and "alphahelper" not in {g["capability"] for g in r["gaps"]}


def test_changed_sees_a_new_or_edited_card_and_a_new_package(tmp_path):
    selftest.build(tmp_path, "fieldkit")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    tools = tmp_path / "fieldkit/desk/tools.yaml"
    tools.write_bytes(tools.read_bytes().replace(b"alpha title", b"alpha title changed"))
    (tmp_path / "fieldkit/newpkg").mkdir()
    (tmp_path / "fieldkit/newpkg/__init__.py").write_text("", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    assert set(core.run_check(tmp_path, "HEAD")["checked"]) == {"tool:alpha", "package:newpkg"}


def test_a_derived_field_alone_is_not_a_changed_card_but_any_other_field_is(tmp_path):
    """G9.2: `harness` is written from domains.yaml by a tool (surfaces.yaml `derived`); rewriting it is no new tool."""
    import yaml
    selftest.build(tmp_path, "fieldkit")
    tools = tmp_path / "fieldkit/desk/tools.yaml"

    def edit(**fields):
        data = yaml.safe_load(tools.read_text(encoding="utf-8"))
        for c in data["tools"]:
            c.update(fields)
        tools.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    edit(harness="core")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    edit(harness="fieldkit")
    assert core.run_check(tmp_path, "HEAD")["checked"] == []
    edit(harness="fieldkit", title="a new title")
    assert "tool:alpha" in core.run_check(tmp_path, "HEAD")["checked"]


def test_aliases_let_the_arsenal_name_a_helper_differently(tmp_path):
    selftest.build(tmp_path, "opencode", ("helper", "3-arsenal"))
    (tmp_path / "internal/arsenal").mkdir(parents=True)
    (tmp_path / "internal/arsenal/manifest.json").write_text(
        json.dumps({"series": [{"entries": [{"id": "astgrep", "detect": {"binaries": ["sg"]}}]}]}), encoding="utf-8")
    sums = tmp_path / "internal/toolbox/SHA256SUMS"
    sums.write_text(sums.read_text() + f"{'1' * 64}  windows-amd64/ast-grep.exe\n", encoding="utf-8")
    gaps = [g for g in core.run_check(tmp_path)["gaps"] if g["capability"] == "ast-grep" and g["surface"] == "3-arsenal"]
    assert gaps == []


def test_a_system_lacking_the_helper_must_be_stated_in_the_manifest(tmp_path):
    selftest.build(tmp_path, "opencode", ("helper", "5-systems"))
    sums = tmp_path / "internal/toolbox/SHA256SUMS"
    assert any(g["surface"] == "5-systems" for g in core.run_check(tmp_path)["gaps"])
    (tmp_path / "internal/arsenal").mkdir(parents=True, exist_ok=True)
    (tmp_path / "internal/arsenal/manifest.json").write_text(json.dumps({"series": [{"entries": [
        {"id": "alphahelper", "detect": {"binaries": ["alphahelper"]}, "absent_on": {"linux": "x", "macos": "y"}}]}]}),
        encoding="utf-8")
    assert not any(g["surface"] == "5-systems" for g in core.run_check(tmp_path)["gaps"])


def test_registered_in_the_cli():
    assert cli.main(["integration", "self-test", "--kind", "fieldkit"]) == 0
    r = subprocess.run([sys.executable, "-m", "fieldkit", "integration", "--help"], capture_output=True, text=True)
    assert "self-test" in r.stdout


def test_a_gathered_tool_is_checked_only_once_its_folder_is_here(tmp_path):
    """toolbox/ is git-ignored: a fresh clone or worktree has no folder to check; a wrong path inside a
    gathered folder is still a gap (F7)."""
    from fieldkit.integration import core
    repo = core.Repo(tmp_path)
    card = {"id": "x", "repo": "o/x", "path": "${FIELDKIT}/toolbox/x/run.py",
            "test": ["python", "-m", "pytest", "${FIELDKIT}/toolbox/x/tests"]}
    path = {"type": "card_path", "what": "no path"}
    test = {"type": "card_test", "what": "no test"}
    assert core.check_rule(repo, {}, path, "x", card) is None
    assert core.check_rule(repo, {}, test, "x", card) is None
    assert core.check_rule(repo, {}, path, "x", dict(card, repo=None)) == "no path"
    (tmp_path / "toolbox" / "x").mkdir(parents=True)
    assert core.check_rule(repo, {}, path, "x", card) == "no path"
    assert core.check_rule(repo, {}, test, "x", card) == "no test"
    named = {"id": "x", "test": ["python", "-m", "pytest", "${FIELDKIT}/tests/test_missing.py"]}
    assert core.check_rule(repo, {}, test, "x", named) == "no test", "a card may not name a test that is not there"
    (tmp_path / "toolbox" / "x" / "tests").mkdir()
    (tmp_path / "toolbox" / "x" / "tests" / "test_a.py").write_text("", encoding="utf-8")
    assert core.check_rule(repo, {}, test, "x", card) is None


def test_a_skill_may_name_a_module_tool_by_the_way_it_is_run(tmp_path):
    from fieldkit.integration import core
    (tmp_path / "skills" / "s").mkdir(parents=True)
    (tmp_path / "skills" / "s" / "SKILL.md").write_text("python -m fieldkit.core.preflight -- CMD", encoding="utf-8")
    repo = core.Repo(tmp_path)
    rule = {"type": "word_in", "files": ["skills/*/SKILL.md"], "token": "command", "pattern": r"fieldkit {command}\b",
            "what": "no skill names it"}
    card = {"id": "preflight", "entry": ["python", "-m", "fieldkit.core.preflight"]}
    assert core.check_rule(repo, {}, rule, "preflight", card) is None
    assert core.check_rule(repo, {}, rule, "other", {"id": "other", "entry": ["python"]}) == "no skill names it"


def test_a_package_whose_card_is_merged_away_is_checked_again(tmp_path):
    # 765b4c507 folded the gaps card into plan: no package was added, so only packages_lost_card sees it.
    tools = tmp_path / "fieldkit/desk/tools.yaml"
    tools.parent.mkdir(parents=True)
    (tmp_path / "fieldkit/foo").mkdir()
    (tmp_path / "fieldkit/foo/__init__.py").write_text("", encoding="utf-8")
    tools.write_text("tools:\n- id: foo\n  path: ${FIELDKIT}/fieldkit/foo/__init__.py\n"
                     "- id: bar\n  path: ${FIELDKIT}/fieldkit/bar.py\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    cap = RULES["fieldkit"]["capabilities"]["package"]
    assert "foo" not in core.changed_names(core.Repo(tmp_path), "HEAD", cap)
    tools.write_text("tools:\n- id: bar\n  path: ${FIELDKIT}/fieldkit/bar.py\n  aliases: [foo]\n", encoding="utf-8")
    _git(tmp_path, "commit", "-qam", "merge foo into bar")
    assert "foo" in core.changed_names(core.Repo(tmp_path), "HEAD~1", cap)


def test_a_merged_card_may_own_the_folded_package(tmp_path):
    tools = tmp_path / "fieldkit/desk/tools.yaml"
    tools.parent.mkdir(parents=True)
    rule = {"what": "package has no card"}
    tools.write_text("tools:\n- id: bar\n  path: ${FIELDKIT}/fieldkit/bar.py\n  aliases: [foo]\n", encoding="utf-8")
    assert core.check_package_card(core.Repo(tmp_path), {}, rule, "foo") == "package has no card"
    tools.write_text("tools:\n- id: bar\n  path: ${FIELDKIT}/fieldkit/bar.py\n  aliases: [foo]\n  packages: [foo]\n",
                     encoding="utf-8")
    assert core.check_package_card(core.Repo(tmp_path), {}, rule, "foo") is None


def test_the_card_list_is_parsed_once_however_many_cards_are_checked(tmp_path, monkeypatch):
    """2026-12-23: once per card. A branch of 180 changed cards took 83 s to check, at every commit, push and batch member."""
    tools = tmp_path / "fieldkit/desk/tools.yaml"
    tools.parent.mkdir(parents=True)
    tools.write_text("tools:\n" + "".join(f"- id: t{i}\n  entry: [python, t{i % 4}.py]\n" for i in range(5)), encoding="utf-8")
    parsed, load = [], core.load_yaml
    monkeypatch.setattr(core, "load_yaml", lambda text: parsed.append(1) or load(text))
    repo = core.Repo(tmp_path)
    said = {i: core.only_one_gap(repo, card, "twice") for i, card in core.load_cards(repo, "fieldkit/desk/tools.yaml").items()}
    assert said == {"t0": "twice: same entry as t4", "t1": None, "t2": None, "t3": None, "t4": "twice: same entry as t0"}
    assert len(parsed) == 1
    tools.write_text("tools: []\n", encoding="utf-8")
    assert core.load_cards(core.Repo(tmp_path), "fieldkit/desk/tools.yaml") == {}      # the next check reads the file again


def _asked(monkeypatch):
    said, real = [], core.Repo.git
    monkeypatch.setattr(core.Repo, "git", lambda self, *a: said.append(a[0]) or real(self, *a))
    return said


def test_a_change_that_touches_no_registry_reads_none_of_them(tmp_path, monkeypatch):
    """G19.132 2026-12-30: a one-line plan change read the 630 KB card list of main three times in each of three checks."""
    selftest.build(tmp_path, "fieldkit")
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "docs/note.md").write_text("one\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    (tmp_path / "docs/note.md").write_text("two\n", encoding="utf-8")
    asked, parsed, load = _asked(monkeypatch), [], core.load_yaml
    monkeypatch.setattr(core, "load_yaml", lambda text: parsed.append(1) or load(text))
    assert core.run_check(tmp_path, "HEAD")["checked"] == []
    assert sorted(set(asked)) == ["diff", "merge-base"] and "show" not in asked
    assert len(parsed) == 1          # the check's own rules: neither the old card list nor the one of today


def test_a_changed_card_list_is_read_from_main_once(tmp_path, monkeypatch):
    selftest.build(tmp_path, "fieldkit")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    base = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    tools = tmp_path / "fieldkit/desk/tools.yaml"
    tools.write_bytes(tools.read_bytes().replace(b"alpha title", b"alpha title changed"))
    asked = _asked(monkeypatch)
    assert core.run_check(tmp_path, base)["checked"] == ["tool:alpha"]
    assert asked.count("show") == 1 and asked.count("merge-base") == 1


def test_a_git_that_does_not_answer_leaves_nothing_out(tmp_path, monkeypatch):
    monkeypatch.setattr(core.Repo, "git", lambda self, *a: (128, ""))
    repo = core.Repo(tmp_path)
    assert not repo.untouched("HEAD", "fieldkit") and repo.fork("main") == "main" and repo.cards_then("HEAD", "x") is None
    monkeypatch.setattr(core.Repo, "git", lambda self, *a: (0, "fieldkit/desk/tools.yaml\nfieldkitty/x\n"))
    repo = core.Repo(tmp_path)
    assert not repo.untouched("HEAD", "fieldkit") and not repo.untouched("HEAD", "fieldkit/desk/tools.yaml")
    assert repo.untouched("HEAD", "fieldkit/desk/tool") and repo.untouched("HEAD", "docs")
