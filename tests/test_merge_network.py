"""Merge group 5 (network): wifi, wlan, show, diagnose, diag, connect, join, reconnect, watchdog, net-webrtc-diag become aliases of network."""
import shlex
import subprocess
import sys

import pytest
import yaml

from fieldkit import aliases as A
from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"
OLD_TO_NEW = (
    ("wifi", ["network"]),
    ("wlan", ["network"]),
    ("show", ["network", "show"]),
    ("diagnose", ["network", "diagnose"]),
    ("diag", ["network", "diagnose"]),
    ("connect", ["network", "connect"]),
    ("join", ["network", "connect"]),
    ("reconnect", ["network", "connect"]),
    ("watchdog", ["network", "watchdog"]),
    ("net-webrtc-diag", ["network", "webrtc"]),
)
REMOVED_CARDS = ("wifi", "watchdog", "net-webrtc-diag", "network-show", "network-diagnose", "network-connect")


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("card_id", REMOVED_CARDS)
def test_duplicate_network_cards_removed(card_id):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert card_id not in cards


@pytest.mark.parametrize("old_name,new_cmd", OLD_TO_NEW)
def test_old_network_name_is_alias_and_runs(old_name, new_cmd):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert old_name in (cards["network"].get("aliases") or [])

    pub_aliases = _load("aliases.yaml")["aliases"]
    alias_key = {"show": "network-show", "connect": "network-connect"}.get(old_name, old_name)
    assert alias_key in pub_aliases
    assert shlex.split(pub_aliases[alias_key]["run"]) == new_cmd

    r_old = subprocess.run(
        [sys.executable, "-m", "fieldkit", old_name, "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    r_new = subprocess.run(
        [sys.executable, "-m", "fieldkit", *new_cmd, "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    assert r_old.returncode == 0, r_old.stderr
    assert r_new.returncode == 0, r_new.stderr

    rc = A.main([alias_key, "--show"], run=lambda argv: 1 / 0)
    assert rc == 0
