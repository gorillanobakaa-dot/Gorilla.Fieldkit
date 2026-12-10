"""The experience layer (G11.36, fieldkit fit): patterns are data, every card they name exists, signs are read
offline, and the CLI prints the next step on every path."""
import json
import sys

import pytest
import yaml

from fieldkit.desk import rationalecheck
from fieldkit.experience import cli, detect


def test_every_pattern_card_is_a_public_card():
    known = {c.get("id") for c in rationalecheck.published()}
    data = detect.load()
    assert data["patterns"], "no patterns"
    missing = {n: [c for c in p["cards"] if c not in known] for n, p in data["patterns"].items()}
    assert not any(missing.values()), missing


def test_every_pattern_is_complete():
    for name, p in detect.load()["patterns"].items():
        assert p.get("title") and p.get("signs") and p.get("cards") and p.get("setup"), name
        assert int(p.get("need", 0)) >= 1, name
        kinds = {"os", "which", "exists", "marker", "hardware", "registry"}
        for s in p["signs"]:
            assert len(kinds & set(s)) == 1, (name, s)
        for step in p["setup"]:
            assert step.get("say") and step.get("cmd", "").startswith("fieldkit "), (name, step)


def test_the_six_owner_patterns_are_there():
    names = set(detect.load()["patterns"])
    assert {"firefox-source", "kernel-tree", "local-models", "github-ci", "thinkpad-thermal", "windows-dev"} <= names


def test_marker_found_and_not_found(tmp_path):
    tree = tmp_path / "work" / "linux"
    tree.mkdir(parents=True)
    for f in ("Kbuild", "Kconfig", "MAINTAINERS"):
        (tree / f).write_text("x")
    assert detect.find_marker(["Kbuild", "Kconfig", "MAINTAINERS"], [tmp_path]) == tree
    assert detect.find_marker(["mach", "moz.configure"], [tmp_path]) is None
    deep = tmp_path / "a" / "b" / "c" / "d" / "e"
    deep.mkdir(parents=True)
    (deep / "mach").write_text("x")
    (deep / "moz.configure").write_text("x")
    assert detect.find_marker(["mach", "moz.configure"], [tmp_path]) is None      # deeper than 3: not walked


def test_pattern_matches_on_score_only(tmp_path):
    (tmp_path / "ff").mkdir()
    (tmp_path / "ff" / "mach").write_text("x")
    (tmp_path / "ff" / "moz.configure").write_text("x")
    data = {"patterns": {
        "firefox-source": {"title": "t", "need": 2, "signs": [{"marker": ["mach", "moz.configure"], "weight": 2}],
                           "cards": ["triage"], "setup": []},
        "never": {"title": "n", "need": 2, "signs": [{"which": ["no-such-program-xyz"], "weight": 1}],
                  "cards": ["triage"], "setup": []}}}
    rows = {r["name"]: r for r in detect.fit(data, [tmp_path])}
    assert rows["firefox-source"]["match"] and rows["firefox-source"]["score"] == 2
    assert not rows["never"]["match"] and rows["never"]["score"] == 0


def test_unset_variable_is_not_guessed(monkeypatch):
    monkeypatch.delenv("FK_NO_SUCH_VAR", raising=False)
    assert detect.expand("%FK_NO_SUCH_VAR%/x") is None


def test_registry_is_none_off_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert detect.registry(r"HKLM\SOFTWARE", "x") is None


def test_cli_json_and_next(capsys, tmp_path):
    assert cli.main(["--json", "--root", str(tmp_path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "matches" in out and out["next"]


def test_cli_text_has_next(capsys, tmp_path):
    assert cli.main(["--all", "--root", str(tmp_path)]) == 0
    assert "NEXT:" in capsys.readouterr().out


def test_setup_unknown_pattern_is_bad_usage(capsys):
    assert cli.main(["setup", "no-such-pattern"]) == 2


def test_setup_prints_steps_and_never_runs_without_run(capsys, monkeypatch):
    ran = []
    from fieldkit import many
    monkeypatch.setattr(many, "run", lambda *a, **k: ran.append(a))
    assert cli.main(["setup", "windows-dev", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["steps"] and not any(s["ran"] for s in out["steps"]) and not ran


def test_agent_adapters_cover_several_agents(capsys, tmp_path):
    adapters = detect.agents()
    assert {"claude-code", "codex", "gemini", "opencode", "any"} <= set(adapters)
    assert cli.main(["--agent", "codex", "--json", "--root", str(tmp_path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rules_file"] == "AGENTS.md" and out["lines"]


def test_list(capsys):
    assert cli.main(["list", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["patterns"]) >= 6


def test_patterns_file_is_plain_yaml():
    yaml.safe_load(detect.PATTERNS.read_text(encoding="utf-8"))
