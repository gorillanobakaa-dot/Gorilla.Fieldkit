"""P79 wave 3 (G15.11): parity-helpers and parity-installed are modes of the parity card; the old names stay aliases."""
import shlex

import pytest
import yaml

from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"
MODES = ("helpers", "installed")


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("mode", MODES)
def test_old_card_is_a_mode_and_its_name_an_alias(mode):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert f"parity-{mode}" not in cards                       # the card count dropped
    argv = cards["parity"]["modes"][mode]
    assert argv == ["python", "-m", "fieldkit", "parity", mode]
    assert shlex.split(_load("aliases.yaml")["aliases"][f"parity-{mode}"]["run"]) == argv[3:]


def test_no_capability_lost_from_the_folded_cards():
    assert not (DESK / "rationale" / "parity-helpers.yaml").exists()
    assert not (DESK / "rationale" / "parity-installed.yaml").exists()
    why = _load("rationale/parity.yaml")["how_it_works"]
    assert "helpers mode" in why and "installed mode" in why
    plain = (DESK / "find_plain.txt").read_text(encoding="utf-8")
    assert "command:parity helpers|" in plain and "command:parity installed|" in plain
