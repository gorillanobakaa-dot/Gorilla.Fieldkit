"""G18.15: the name tables know the 5.6 ids; the family word still resolves to the 5.5 entry (owner's ladder)."""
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
    assert names.index("claude-opus-5-5") < names.index("claude-opus-5-6")
    assert names.index("claude-sonnet-5-5") < names.index("claude-sonnet-5-6")
