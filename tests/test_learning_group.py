"""G19.557: the learning harness has one card and one group.

The group `learning` in docs/groups.yaml lists its tools, the method group no longer
claims them (every .py file has exactly one group), and the card learning-harness
in fieldkit/desk/tools.yaml names the wiring tool and this test.
"""
from pathlib import Path

from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[1]
LEARNING_FILES = [
    "method/lessons.py",
    "method/lessonwire.py",
    "method/notice.py",
    "method/learned.py",
    "method/mistakes.py",
    "method/repairlesson.py",
]


def _groups():
    return load_yaml((ROOT / "docs" / "groups.yaml").read_text(encoding="utf-8"))["groups"]


def _group(name):
    found = [g for g in _groups() if g.get("name") == name]
    assert len(found) == 1, f"expected one group named {name!r}, found {len(found)}"
    return found[0]


def test_learning_group_lists_every_learning_tool():
    sources = _group("learning")["sources"]
    for rel in LEARNING_FILES:
        assert rel in sources, f"{rel} is not in the learning group"
        assert (ROOT / "fieldkit" / rel).is_file(), f"{rel} does not exist"


def test_methods_group_no_longer_claims_the_learning_tools():
    exclude = _group("methods").get("exclude") or []
    for rel in LEARNING_FILES:
        assert rel in exclude, f"{rel} would be in two groups"


def test_learning_card_names_the_wiring_tool_and_this_test():
    text = (ROOT / "fieldkit" / "desk" / "tools.yaml").read_text(encoding="utf-8")
    cards = load_yaml(text)
    if isinstance(cards, dict):
        cards = cards.get("tools") or []
    card = [c for c in cards if c.get("id") == "learning-harness"]
    assert len(card) == 1, "one card learning-harness in tools.yaml"
    card = card[0]
    assert card["entry"][-2:] == ["lessons", "wire"]
    assert card["path"].endswith("fieldkit/method/lessonwire.py")
    assert card["test"][-1].endswith("tests/test_learning_group.py")
    assert card["platforms"] == ["linux", "windows"]
