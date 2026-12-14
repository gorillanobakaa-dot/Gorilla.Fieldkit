"""P79 wave 5 (stage 1): the four watchdog-* cards are modes of card watchdog; the old names still run the same command."""
import yaml

from fieldkit.core import settings

OLD = ("status", "test", "pause", "install")


def _cards():
    text = (settings.ROOT / "fieldkit" / "desk" / "tools.yaml").read_text(encoding="utf-8")
    return {c["id"]: c for c in yaml.safe_load(text)["tools"]}


def _aliases():
    text = (settings.ROOT / "fieldkit" / "desk" / "aliases_generated.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["aliases"]


def test_old_cards_are_gone_and_modes_exist():
    cards = _cards()
    for m in OLD:
        assert f"watchdog-{m}" not in cards
        assert cards["watchdog"]["modes"][m][:4] == ["python", "-m", "fieldkit", "watchdog"]


def test_old_names_run_the_same_command():
    cards, aliases = _cards(), _aliases()
    for m in OLD:
        assert aliases[f"watchdog-{m}"]["run"].split() == cards["watchdog"]["modes"][m][3:]


def test_no_safety_field_is_lost():
    folded = _cards()["watchdog"]["folded"]
    assert folded["status"]["safety"] == "read-only"
    assert folded["pause"]["safety"] == "changes-things" and folded["pause"]["inputs"] == ["minutes"]
    assert folded["install"]["platforms"] == ["linux"] and folded["install"]["platforms_why"]
