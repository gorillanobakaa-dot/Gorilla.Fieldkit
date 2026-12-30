"""G18.15: the name tables know the 5.6 ids; the word `opus` resolves to 5.6 like the profiles (G17.108), and so does `sonnet`
(owner 2026-12-29: workers run on Sonnet 5.6)."""
from pathlib import Path

import yaml

L = Path(__file__).resolve().parent.parent / "fieldkit" / "lifecycle"


def _load(name):
    return yaml.safe_load((L / name).read_text(encoding="utf-8"))["models"]


def test_names_and_profiles_know_56():
    names, prof = _load("modelnames.yaml"), _load("profiles.yaml")
    for m in ("claude-opus-5-6", "claude-sonnet-5-6"):
        assert m in names and m in prof
        assert prof[m]["price"] == m


def test_family_word_keeps_first_entry():
    names = list(_load("modelnames.yaml"))
    assert names.index("claude-opus-5-6") < names.index("claude-opus-5-5")
    assert names.index("claude-sonnet-5-6") < names.index("claude-sonnet-5-5")


def test_the_short_word_and_the_job_table_name_the_same_version():
    """2026-12-30: the table said Sonnet 5.6, the word `sonnet` still meant 5.5, and the keeper types the word."""
    from fieldkit.lifecycle import modelnames
    table = yaml.safe_load((L / "profiles.yaml").read_text(encoding="utf-8"))["difficulty"]["levels"]
    for level, word in (("normal", "sonnet"), ("hard", "opus")):
        assert modelnames.resolve(word)["id"] == table[level]["claude"]["executor"], word
