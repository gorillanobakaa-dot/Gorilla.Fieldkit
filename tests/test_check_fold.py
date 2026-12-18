"""P79 wave 2: each X-check card is the check mode of card X; the old name stays an alias with the same command."""
import shlex

import pytest
import yaml

from fieldkit.core import settings

PAIRS = ("office", "peers-link")
WINTWEAK_CHECKS = (
    "win11-visual-effects win11-update-distribution win11-copilot win11-recommendations "
    "win11-xbox-services win11-services win11-update-deferral win11-app-debloat win11-onedrive "
    "win11-explorer-separate win11-text-input-guard"
).split()


def _cards():
    text = (settings.ROOT / "fieldkit" / "desk" / "tools.yaml").read_text(encoding="utf-8")
    return {c["id"]: c for c in yaml.safe_load(text)["tools"]}


def _aliases():
    text = (settings.ROOT / "fieldkit" / "desk" / "aliases.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["aliases"]


@pytest.mark.parametrize("name", PAIRS)
def test_old_name_runs_the_same_command_as_check_mode(name):
    cards, aliases = _cards(), _aliases()
    assert f"{name}-check" not in cards                      # the card count dropped
    mode = cards[name]["modes"]["check"]
    assert mode[:3] == ["python", "-m", "fieldkit"]
    assert shlex.split(aliases[f"{name}-check"]["run"]) == mode[3:]     # same command, so same output


@pytest.mark.parametrize("name", PAIRS)
def test_no_field_of_the_check_card_is_lost(name):
    check = _cards()[name]["check"]
    assert check["safety"] and check["effects"]
    if name in ("office", "peers-link"):
        assert check["inputs"] and check["platforms"]
    if name == "peers-link":
        assert check["platforms_why"]
