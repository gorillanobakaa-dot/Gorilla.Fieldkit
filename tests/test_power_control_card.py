"""G14.36: the power tool is built in: a card in the registry and a plain-language rationale."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_power_control_card_and_rationale():
    cards = yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))
    rows = cards["tools"] if isinstance(cards, dict) else cards
    card = next(c for c in rows if c.get("id") == "power-control")
    assert card["path"].endswith("fieldkit/power/control.py")
    assert set(card["platforms"]) == {"windows", "linux", "darwin"}
    r = yaml.safe_load((ROOT / "fieldkit/desk/rationale/power-control.yaml").read_text(encoding="utf-8"))
    for k in ("problem", "analogy", "it_term", "protects_against", "limits"):
        assert r.get(k)
