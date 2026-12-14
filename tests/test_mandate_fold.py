"""P79 wave 3 (G15.11): mandate-doctor, -renew, -receive and -prereqs are modes of the mandate card; the old names stay aliases."""
import shlex

import pytest
import yaml

from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"
MODES = ("doctor", "renew", "receive", "prereqs")


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("mode", MODES)
def test_old_card_is_a_mode_and_its_name_an_alias(mode):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert f"mandate-{mode}" not in cards                      # the card count dropped
    argv = cards["mandate"]["modes"][mode]
    assert argv == ["python", "-m", "fieldkit", "mandate", mode]
    aliases = {**_load("aliases_generated.yaml")["aliases"], **_load("aliases.yaml")["aliases"]}
    assert shlex.split(aliases[f"mandate-{mode}"]["run"]) == argv[3:]


def test_no_capability_lost_from_the_folded_cards():
    for mode in MODES:
        assert not (DESK / "rationale" / f"mandate-{mode}.yaml").exists()
    why = _load("rationale/mandate.yaml")["how_it_works"]
    assert all(f"{mode} mode" in why for mode in MODES)
    plain = (DESK / "find_plain.txt").read_text(encoding="utf-8")
    assert all(f"command:mandate {mode}|" in plain for mode in MODES)
