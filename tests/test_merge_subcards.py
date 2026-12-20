"""Merge group 15 (subcards): collapse subcommand cards of ship, voice, office, image, power, laptop into one card each."""
import pytest
import yaml

from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"
COLLAPSED = {
    "office": ("office-convert", "office-read", "office-scrub", "office-deliver"),
    "laptop": ("laptop-cpu", "laptop-alerts-say", "laptop-sound", "laptop-volume", "laptop-video"),
    "power-control": ("power-incidents", "power-investigate", "power-drift", "power-audit"),
    "voice": ("voice-hook", "voice-doctor", "voice-install", "voice-say", "voice-clean"),
    "ship": (
        "ship-push-tag", "ship-gh-release", "ship-tags", "ship-gaps",
        "ship-doctor", "ship-watch", "ship-batch-collect", "ship-batch-build",
        "ship-batch-run", "ship-batch-status", "ship-batch-select",
    ),
    "image": ("image-doctor", "image-accept", "image-squash", "image-compare", "image-ocr", "image-privacy"),
}


def _cards():
    return {c["id"]: c for c in yaml.safe_load((DESK / "tools.yaml").read_text(encoding="utf-8"))["tools"]}


@pytest.mark.parametrize("parent,children", list(COLLAPSED.items()))
def test_subcards_collapsed_into_parent_with_aliases(parent, children):
    cards = _cards()
    assert parent in cards
    aliases = set(cards[parent].get("aliases") or [])
    for child in children:
        assert child not in cards, f"{child} should be collapsed into {parent}"
        assert child in aliases, f"{child} should be listed in {parent}.aliases"
