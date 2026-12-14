"""P79 wave 4 (G15.11): the tidy-X cards are modes of the tidy card; the old names stay aliases."""
import shlex

import pytest
import yaml

from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"
MODES = ("status", "prove", "plan", "run", "verify")


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("mode", MODES)
def test_old_card_is_a_mode_and_its_name_an_alias(mode):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert f"tidy-{mode}" not in cards                         # the card count dropped
    argv = cards["tidy"]["modes"][mode]
    assert argv == ["python", "-m", "fieldkit", "tidy", mode]
    assert shlex.split(_load("aliases.yaml")["aliases"][f"tidy-{mode}"]["run"]) == argv[3:]
    assert not (DESK / "rationale" / f"tidy-{mode}.yaml").exists()
    plain = (DESK / "find_plain.txt").read_text(encoding="utf-8")
    assert f"command:tidy {mode}|" in plain and f"tool:tidy-{mode}|" not in plain


def test_no_capability_lost_from_the_folded_cards():
    why = _load("rationale/tidy.yaml")["how_it_works"]
    for mode in MODES:
        assert f"{mode} mode" in why
    marks = _load("undo_marks.yaml")
    assert "tidy-run" not in str(list(marks)) and "tidy" in str(marks)
