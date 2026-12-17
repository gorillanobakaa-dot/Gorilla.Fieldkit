"""G14.35: the cable power verb has a short fk name with a plain line (VISION test 5)."""
from fieldkit import aliases as A


def test_peer_power_runs_the_link_power_verb():
    names, _ = A.load(local="/nonexistent")
    entry = names["peer-power"]
    words, missing = A.expand(entry, ["poweroff", "vaio"], {})
    assert not missing
    assert words[:5] == ["peers", "link", "power", "poweroff", "--device"] and "vaio" in words
    assert "--apply" not in entry["run"], "the short name only shows; a real power-off needs the owner's order"
