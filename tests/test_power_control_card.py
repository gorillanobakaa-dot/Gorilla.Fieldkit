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


def test_agent_discover_fna_offers_power_control_on_a_mac(tmp_path):
    """Main was red on macOS (e2e-fieldkit-find-darwin): `agent discover fna` (a typo of "fan") found nothing, because
    the one search ranked another card ahead of power-control, the only heat tool that runs on a Mac. Runs on every OS."""
    from unittest import mock

    import pytest

    from fieldkit import agent
    from fieldkit.desk import finder

    if finder.find_binary() is None:
        pytest.skip("the fieldkit-find program is not built here")
    from fieldkit.core import host as hostmod

    # host() is cached: another test in this worker may already have cached the real system (CI under xdist), and
    # then the Darwin patch below never reached platform_ok and thermal-monitor was offered (PR 1995, 2026-12-19).
    hostmod.host.cache_clear()
    try:
        with mock.patch.dict(hostmod.SYSTEMS, dict.fromkeys(hostmod.SYSTEMS, "Darwin")), \
                mock.patch("fieldkit.desk.findstart.system", return_value="darwin"), \
                mock.patch("fieldkit.desk.finder.home", return_value=tmp_path):
            offered = [r["tool"] for r in agent.discover("fna")]
    finally:
        hostmod.host.cache_clear()          # never leave a fake Mac cached for the next test
    assert "power-control" in offered, offered
    assert "thermal-monitor" not in offered, offered          # it does not run on a Mac, so it is never offered there
