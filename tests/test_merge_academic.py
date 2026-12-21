"""Tool merge phase 2 (P59), area academic: old cards are aliases of `academic`."""
import pytest
import yaml

from fieldkit.core import settings

CHILDREN = ('academic-countries', 'academic-types', 'academic-init', 'academic-setup', 'academic-next', 'academic-refs', 'academic-style', 'academic-language', 'academic-words', 'academic-dashes', 'academic-structure', 'academic-plagiarism', 'academic-extract', 'academic-search', 'academic-accessed', 'academic-build', 'academic-template', 'academic-finish', 'academic-check', 'academic-brief', 'academic-record', 'academic-date', 'academic-portfolio', 'academic-menu', 'academic-shortcut', 'academic-local', 'academic-preflight')


def _cards():
    p = settings.ROOT / "fieldkit" / "desk" / "tools.yaml"
    return {c["id"]: c for c in yaml.safe_load(p.read_text(encoding="utf-8"))["tools"]}


@pytest.mark.parametrize("child", CHILDREN)
def test_child_is_an_alias_of_academic(child):
    cards = _cards()
    assert child not in cards
    assert child in cards["academic"]["aliases"]
