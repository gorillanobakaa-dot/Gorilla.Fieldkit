"""G16.10: the outreach list covers the five kinds of group and the draft says the four plain things; no forum or social media."""
from pathlib import Path

import yaml

D = Path(__file__).resolve().parent.parent / "docs" / "outreach"


def test_groups_cover_every_kind_and_nothing_is_sent():
    data = yaml.safe_load((D / "GROUPS.yaml").read_text(encoding="utf-8"))
    assert set(data["batches"]) == {"adhd", "dyslexia", "autism", "bipolar", "digital_inclusion"}
    assert all(data["batches"][k] for k in data["batches"])
    assert data["state"] == "draft"


def test_draft_says_the_four_things_and_no_social_media():
    text = (D / "EMAIL-DRAFT.md").read_text(encoding="utf-8")
    for part in ("Who it is for", "Free", "Offline", "What it cannot do yet"):
        assert part in text
    for bad in ("twitter", "facebook", "reddit", "forum post"):
        assert bad not in text.lower()
