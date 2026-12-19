"""Group 17 (wintweak): win11 and win11-* become aliases of wintweak; one card; old names keep working."""
import subprocess
import sys

import yaml

from fieldkit.core import settings

OLD_NAMES = (
    "win11",
    "win11-modules",
    "win11-fit",
    "win11-oem",
    "win11-visual-effects",
    "win11-update-distribution",
    "win11-copilot",
    "win11-recommendations",
    "win11-xbox-services",
    "win11-services",
    "win11-update-deferral",
    "win11-app-debloat",
    "win11-onedrive",
    "win11-explorer-separate",
    "win11-explorer-dump",
    "win11-text-input-guard",
)


def _run(*args):
    return subprocess.run(
        [sys.executable, "-m", "fieldkit", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def test_wintweak_is_one_card_with_all_win11_aliases():
    doc = yaml.safe_load((settings.ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in doc["tools"]}
    assert "wintweak" in by_id
    aliases = set(by_id["wintweak"].get("aliases") or [])
    for name in OLD_NAMES:
        assert name not in by_id, f"duplicate card still present: {name}"
        assert name in aliases, f"missing alias on wintweak card: {name}"


def test_win11_aliases_present_in_aliases_yaml():
    doc = yaml.safe_load((settings.ROOT / "fieldkit/desk/aliases.yaml").read_text(encoding="utf-8"))
    aliases = doc["aliases"]
    for name in OLD_NAMES:
        assert name in aliases, f"missing alias in aliases.yaml: {name}"
        assert aliases[name]["run"].startswith("wintweak win11")


def test_win11_and_wintweak_win11_give_same_result():
    old = _run("win11", "--help")
    new = _run("wintweak", "win11", "--help")
    assert old.returncode == 0
    assert new.returncode == old.returncode
    clean = lambda s: [l for l in s.splitlines() if "fieldkit trim show" not in l]
    assert clean(new.stdout) == clean(old.stdout)
