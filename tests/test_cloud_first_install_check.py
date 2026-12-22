"""P133: the cloud first-install check names the three things to look at first and the three things to prove."""
from pathlib import Path

TEXT = (Path(__file__).resolve().parents[1] / "docs" / "CLOUD-FIRST-INSTALL-CHECK.md").read_text(encoding="utf-8")


def test_the_check_lists_cost_settings_and_setup_script():
    for w in ("Cost against quota", ".claude", "Setup script"):
        assert w in TEXT


def test_the_check_proves_hooks_loops_and_cost_brakes():
    for w in ("Do hooks run?", "Do loops run?", "Do cost brakes run?", "Not for production"):
        assert w in TEXT
