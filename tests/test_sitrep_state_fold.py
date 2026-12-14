"""P79 wave 6 (stage 1): the sitrep-state card is mode state of card sitrep; the old name still runs the same command."""
import yaml

from fieldkit.core import settings


def _cards():
    text = (settings.ROOT / "fieldkit" / "desk" / "tools.yaml").read_text(encoding="utf-8")
    return {c["id"]: c for c in yaml.safe_load(text)["tools"]}


def test_old_card_gone_and_mode_exists():
    cards = _cards()
    assert "sitrep-state" not in cards
    assert cards["sitrep"]["modes"]["state"] == ["python", "-m", "fieldkit", "sitrep", "state"]


def test_no_safety_field_or_e2e_is_lost():
    card = _cards()["sitrep"]
    assert card["folded"]["state"]["safety"] == "reversible"
    assert card["folded"]["state"]["inputs"] == ["verb", "dir"]
    assert card["e2e"]["linux"] == "e2e-sitrep-state-linux"
