"""Tool merge phase 2 (P59), area gh: the 14 gh-* cards are one card `gh` with aliases."""
import pytest
import yaml

from fieldkit.core import settings

CHILDREN = ("gh-pr", "gh-log", "gh-speed", "gh-findings", "gh-runs", "gh-branches", "gh-rerun",
            "gh-update", "gh-close", "gh-supersede", "gh-limits", "gh-docs", "gh-runners", "gh-cache")


def _cards():
    p = settings.ROOT / "fieldkit" / "desk" / "tools.yaml"
    return {c["id"]: c for c in yaml.safe_load(p.read_text(encoding="utf-8"))["tools"]}


@pytest.mark.parametrize("child", CHILDREN)
def test_child_is_an_alias_of_gh(child):
    cards = _cards()
    assert child not in cards
    assert child in cards["gh"]["aliases"]
