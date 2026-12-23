"""G17.92: the profiles and the name table choose Opus 5.6; 5.5 stays a known name (history rows keep it)."""
from pathlib import Path

import yaml

L = Path(__file__).resolve().parent.parent / "fieldkit" / "lifecycle"


def _profiles():
    return yaml.safe_load((L / "profiles.yaml").read_text(encoding="utf-8"))


def test_no_profile_choice_names_opus_5_5():
    d = _profiles()
    d.pop("models")
    assert "claude-opus-5-5" not in yaml.dump(d)
    assert "claude-opus-5-6" in yaml.dump(d)


def test_profile_model_table_knows_both():
    m = _profiles()["models"]
    assert m["claude-opus-5-6"]["name"] == "Opus 5.6" and m["claude-opus-5-5"]["name"] == "Opus 5.5"


def test_family_opus_resolves_to_5_6_and_5_5_still_resolves():
    from fieldkit.lifecycle import modelnames
    assert modelnames.resolve("opus")["short"] == "opus-5-6"
    assert modelnames.resolve("claude-opus-5-5")["short"] == "opus-5-5"
    assert modelnames.resolve("opus-5.6")["short"] == "opus-5-6"
