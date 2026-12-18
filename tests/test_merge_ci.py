"""Merge group 9 (ci): ci-steps, ciaudit, strikes, triage, triage-learn, flaky become aliases of ci."""
import shlex
import subprocess
import sys

import pytest
import yaml

from fieldkit import aliases as A
from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"
OLD_TO_SUB = (
    ("ci-steps", "steps"),
    ("ciaudit", "audit"),
    ("strikes", "strikes"),
    ("triage", "triage"),
    ("triage-learn", "triage-learn"),
    ("flaky", "flaky"),
)
REMOVED_CARDS = ("ciaudit", "strikes", "triage", "flaky")


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("card_id", REMOVED_CARDS)
def test_duplicate_ci_cards_removed(card_id):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert card_id not in cards


@pytest.mark.parametrize("old_name,subcmd", OLD_TO_SUB)
def test_old_ci_name_is_alias_and_runs(old_name, subcmd):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert old_name in (cards["ci"].get("aliases") or [])
    assert subcmd in (cards["ci"].get("modes") or {})

    pub_aliases = _load("aliases.yaml")["aliases"]
    assert old_name in pub_aliases
    assert shlex.split(pub_aliases[old_name]["run"])[:2] == ["ci", subcmd]

    r_old = subprocess.run(
        [sys.executable, "-m", "fieldkit", old_name, "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    r_new = subprocess.run(
        [sys.executable, "-m", "fieldkit", "ci", subcmd, "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    assert r_old.returncode == 0, r_old.stderr
    assert r_new.returncode == 0, r_new.stderr

    rc = A.main([old_name, "--show"], run=lambda argv: 1 / 0)
    assert rc == 0
