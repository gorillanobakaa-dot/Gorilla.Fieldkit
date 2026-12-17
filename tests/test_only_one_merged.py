"""P52 (ONLY ONE): a merged card is retired with merged_into a live card that lists it under old_names, and the
live card no longer needs the only-one baseline."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CARDS = {c["id"]: c for c in yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]}
BASELINE = {ln.split("#")[0].strip() for ln in
            (ROOT / "fieldkit/desk/only_one_baseline.txt").read_text(encoding="utf-8").splitlines()} - {""}


def test_antigravity_is_one_card():
    old, live = CARDS["antigravity-bridge"], CARDS["antigravity-harness"]
    assert old.get("retired") and old.get("merged_into") == "antigravity-harness"
    assert "antigravity-bridge" in (live.get("old_names") or [])
    assert {"sessions", "send", "bind-check"} <= set(live["inputs"][0]["choices"])
    assert not {"antigravity-bridge", "antigravity-harness"} & BASELINE


def test_every_merged_card_points_at_a_live_card():
    for cid, card in CARDS.items():
        target = card.get("merged_into")
        if target:
            assert card.get("retired"), cid
            assert target in CARDS and not CARDS[target].get("retired"), cid
            assert cid in (CARDS[target].get("old_names") or []), cid


def test_no_live_card_shares_an_entry_outside_the_baseline():
    seen = {}
    for cid, card in CARDS.items():
        if card.get("retired") or cid in BASELINE or not card.get("entry"):
            continue
        key = tuple(map(str, card["entry"]))
        assert key not in seen, f"{cid} and {seen.get(key)} start the same command: merge them"
        seen[key] = cid
