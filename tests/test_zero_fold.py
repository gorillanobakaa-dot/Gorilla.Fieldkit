"""P79 wave 5 (stage 2): zero-anchor, zero-chain and zero-hooks are modes of card zero; no safety field is lost."""
import yaml

from fieldkit.core import settings

OLD = ("anchor", "chain", "hooks")

def _cards():
    text = (settings.ROOT / "fieldkit" / "desk" / "tools.yaml").read_text(encoding="utf-8")
    return {c["id"]: c for c in yaml.safe_load(text)["tools"]}

def test_old_cards_are_gone_and_modes_exist():
    cards = _cards()
    for m in OLD:
        assert f"zero-{m}" not in cards
        assert cards["zero"]["modes"][m] == ["python", "-m", "fieldkit", "zero", m]

def test_no_safety_field_is_lost():
    folded = _cards()["zero"]["folded"]
    assert folded["hooks"]["safety"] == "read-only"
    assert folded["anchor"]["safety"] == "reversible" and folded["chain"]["inputs"] == ["action"]
    for m in OLD:
        assert (settings.ROOT / folded[m]["test"]).exists()
