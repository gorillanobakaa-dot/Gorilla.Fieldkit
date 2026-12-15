"""Free-account sign-in screen (I-69): list installed agents, steps in the chosen language."""
import json

from fieldkit.signin import cli


def test_lists_only_installed_and_defaults_to_english(capsys):
    assert cli.main(["--json"], which=lambda e: "x" if e == "claude" else None) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["lang"] == "en"
    assert [a["agent"] for a in d["agents"] if a["installed"]] == ["claude"]


def test_language_by_number_and_steps(capsys):
    assert cli.main(["codex", "--lang", "2"], which=lambda e: None) == 0
    out = capsys.readouterr().out
    assert "neinstalat" in out and "codex login" in out


def test_unknown_agent_is_bad_usage():
    assert cli.main(["nope"]) == 2
