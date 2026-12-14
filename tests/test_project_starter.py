"""G12.6: the project starter kit: every file, no overwrite, an empty vision is a finding, the hook, the draft."""
import yaml

from fieldkit.project import starter


def test_every_template_is_complete_and_paths_unique():
    ts = starter.templates()
    assert len({t["path"] for t in ts}) == len(ts)
    for t in ts:
        assert t["path"] and t["purpose"] and t["read_by"] and t["body"].strip(), t["id"]
    need = {"README.md", "LICENSE", ".gitignore", ".editorconfig", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md",
            "CODE_OF_CONDUCT.md", "AGENTS.md", "PHILOSOPHY.md", "docs/VISION.md", "docs/ROADMAP.md", "docs/PLAN.md",
            "docs/GLOSSARY.md", "docs/adr/0001-record-architecture-decisions.md", "vision.yaml"}
    assert need <= {t["path"] for t in ts}


def test_conduct_only_for_public_and_agent_files_are_pointers():
    assert "CODE_OF_CONDUCT.md" not in {t["path"] for t in starter.plan(False)}
    assert "CODE_OF_CONDUCT.md" in {t["path"] for t in starter.plan(True)}
    by = {t["id"]: t for t in starter.templates()}
    for k in ("claude", "gemini"):
        assert "AGENTS.md" in by[k]["body"] and len(by[k]["body"]) < 200


def test_new_writes_all_and_never_overwrites(tmp_path):
    r = starter.new("demo", tmp_path, public=True, goal="Sort photos by date")
    f = tmp_path / "demo"
    assert len(r["wrote"]) == len(starter.plan(True))
    assert "Sort photos by date" in (f / "README.md").read_text(encoding="utf-8")
    assert "{yml,yaml,json,md}" in (f / ".editorconfig").read_text(encoding="utf-8")
    (f / "README.md").write_text("mine", encoding="utf-8")
    r2 = starter.new("demo", tmp_path, public=True)
    assert r2["wrote"] == [] and (f / "README.md").read_text(encoding="utf-8") == "mine"


def test_bad_name_refused(tmp_path):
    for bad in ("a b", "../x", ""):
        try:
            starter.new(bad, tmp_path)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_empty_vision_is_a_finding(tmp_path):
    starter.new("e", tmp_path)                      # no goal: the placeholder goal is an empty vision
    r = starter.check(tmp_path / "e")
    assert r["vision"] == "empty" and any(x.startswith("EMPTY VISION") for x in r["findings"])
    assert starter.main(["check", str(tmp_path / "e")]) == 3


def test_filled_vision_passes_and_draft_is_not_confirmed(tmp_path):
    starter.new("ok", tmp_path, goal="Sort photos")
    r = starter.check(tmp_path / "ok")
    assert r["vision"] == "draft" and r["findings"] == []
    vy = tmp_path / "ok" / "vision.yaml"
    d = yaml.safe_load(vy.read_text(encoding="utf-8"))
    d["confirmed"] = True
    vy.write_text(yaml.safe_dump(d), encoding="utf-8")
    assert starter.check(tmp_path / "ok")["vision"] == "confirmed"


def test_missing_and_empty_files_found_then_fixed(tmp_path):
    starter.new("m", tmp_path, goal="g")
    f = tmp_path / "m"
    (f / "SECURITY.md").unlink()
    (f / "CHANGELOG.md").write_text("  \n", encoding="utf-8")
    r = starter.check(f)
    assert "missing: SECURITY.md" in r["findings"] and "empty: CHANGELOG.md" in r["findings"]
    out = starter.fix(f)
    assert "SECURITY.md" in out["wrote"] and (f / "SECURITY.md").read_text(encoding="utf-8").strip()


def test_draft_reads_readme_and_is_unconfirmed(tmp_path):
    (tmp_path / "README.md").write_text("# T\n\nA tool that renames holiday photos.\n", encoding="utf-8")
    out = starter.draft(tmp_path)
    d = yaml.safe_load((tmp_path / "vision.yaml").read_text(encoding="utf-8"))
    assert "renames holiday photos" in d["goal"] and d["confirmed"] is False and "vision.yaml" in out["wrote"]
    assert starter.draft(tmp_path)["wrote"] == []   # a draft is left alone


def test_hook_line_asks_or_drafts_and_is_silent_when_filled(tmp_path):
    (tmp_path / ".git").mkdir()
    assert "interview" in starter.hook_line(tmp_path, unattended=False)
    u = starter.hook_line(tmp_path, unattended=True)
    assert "do not wait" in u
    starter.draft(tmp_path, "x")
    assert starter.hook_line(tmp_path, unattended=False) == ""


def test_session_start_hook_adds_the_line_for_an_unregistered_project(tmp_path, capsys):
    import json
    from fieldkit.cookbook import cli
    (tmp_path / ".git").mkdir()
    assert cli.hook(json.dumps({"cwd": str(tmp_path)})) == 0
    assert "VISION EMPTY" in capsys.readouterr().out
    starter.draft(tmp_path, "x")
    assert cli.hook(json.dumps({"cwd": str(tmp_path)})) == 0
    assert capsys.readouterr().out == ""


def test_interview_is_short_with_defaults():
    iv = starter.interview()
    assert len(iv["questions"]) <= iv["max_questions"] <= 7
    for q in iv["questions"]:
        assert q["default"] and q["ask"]
