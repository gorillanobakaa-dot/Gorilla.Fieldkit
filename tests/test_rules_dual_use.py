"""Test 6 (dual use) is in the core rules and VISION (G15.37)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_core_rules_name_dual_use():
    text = (ROOT / "rules" / "CORE.md").read_text(encoding="utf-8")
    assert "(6) dual use" in text


def test_vision_has_six_tests():
    text = (ROOT / "docs" / "VISION.md").read_text(encoding="utf-8")
    assert "six tests" in text and "Human-ready with no model and no network" in text
