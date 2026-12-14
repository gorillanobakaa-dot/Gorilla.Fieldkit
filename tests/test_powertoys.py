"""G14.65 (I-67): PowerToys profiles - preview, backup before write, read back, exact undo."""
import json

import pytest

from fieldkit.method import powertoys as pt

START = {"enabled": {"FancyZones": False, "Awake": False, "PowerToys Run": True, "Color Picker": True,
                     "Keyboard Manager": True, "Always On Top": False}, "other": {"keep": 1}}


@pytest.fixture
def env(tmp_path, monkeypatch):
    d = tmp_path / "PowerToys"
    d.mkdir()
    (d / "settings.json").write_text(json.dumps(START), encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_POWERTOYS_SETTINGS", str(d))
    monkeypatch.setenv("FIELDKIT_POWERTOYS_HOME", str(tmp_path / "home"))
    return d / "settings.json"


def enabled(f):
    return json.loads(f.read_text(encoding="utf-8"))["enabled"]


def test_every_profile_has_a_plain_line_and_modules():
    for name, p in pt.profiles().items():
        assert p["plain"] and p["enable"], name


def test_a_preview_writes_nothing(env):
    before = env.read_bytes()
    r = pt.apply("agent-dev")
    assert r["status"] == "preview" and ("FancyZones", False, True) in r["change"]
    assert env.read_bytes() == before


def test_names_match_without_case_or_spaces_and_unknown_modules_are_reported_not_made(env):
    r = pt.show("agent-dev")
    assert "Always On Top" in [c[0] for c in r["change"]]
    assert "hosts" in r["missing"] and "Hosts" not in enabled(env)


def test_apply_saves_the_old_settings_first_then_undo_puts_them_back_exactly(env):
    before = env.read_bytes()
    r = pt.apply("minimal", do_apply=True)
    assert r["status"] == "applied" and enabled(env)["Keyboard Manager"] is False
    assert json.loads(env.read_text(encoding="utf-8"))["other"] == {"keep": 1}      # nothing else touched
    assert (pt.home() / "backups").is_dir() and r["backup"]
    assert pt.undo()["status"] == "undone"
    assert env.read_bytes() == before
    assert pt.undo()["status"] == "nothing-to-undo"


def test_a_second_apply_of_the_same_profile_changes_nothing(env):
    pt.apply("minimal", do_apply=True)
    assert pt.apply("minimal", do_apply=True)["status"] == "nothing-to-change"


def test_unknown_profile_and_missing_settings_are_refused(env, tmp_path, monkeypatch):
    assert pt.show("nope")["rc"] == 2
    monkeypatch.setenv("FIELDKIT_POWERTOYS_SETTINGS", str(tmp_path / "empty"))
    assert pt.show("minimal")["rc"] == 3


def test_the_cli_lists_and_shows(env, capsys):
    assert pt.main(["profile", "list"]) == 0
    assert "accessibility" in capsys.readouterr().out
    assert pt.main(["profile", "show", "minimal"]) == 0
    assert "Keyboard Manager: on -> off" in capsys.readouterr().out
