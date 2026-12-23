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


def test_both_opus_names_resolve_and_the_family_word_follows_the_profiles():
    """The owner approved the PROFILES move (inbox item 650). What the bare word `opus` means is the owner's ladder
    (tests/test_g18_15_model_names_56.py): it still names the 5.5 entry, and this change does not touch it."""
    from fieldkit.lifecycle import modelnames
    assert modelnames.resolve("opus")["short"] == "opus-5-6"
    assert modelnames.resolve("claude-opus-5-6")["short"] == "opus-5-6"
    assert modelnames.resolve("claude-opus-5-5")["short"] == "opus-5-5"
    assert modelnames.resolve("opus-5.6")["short"] == "opus-5-6"
