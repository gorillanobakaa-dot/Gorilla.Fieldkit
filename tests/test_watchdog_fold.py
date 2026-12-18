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
    """Merge group 5: the watchdog card itself became `network watchdog`; its four modes still exist there."""
    from fieldkit.network import cli as ncli
    cards = _cards()
    assert "watchdog" not in cards
    for m in OLD:
        assert f"watchdog-{m}" not in cards
        a = ncli.build_parser().parse_args(["watchdog", m])
        assert a.wd_action == m


def test_old_names_run_the_same_command():
    aliases = _aliases()
    for m in OLD:
        assert aliases[f"watchdog-{m}"]["run"].split() == ["watchdog", m]
    assert yaml.safe_load((settings.ROOT / "fieldkit" / "desk" / "aliases.yaml").read_text(encoding="utf-8"))["aliases"]["watchdog"]["run"] == "network watchdog"
