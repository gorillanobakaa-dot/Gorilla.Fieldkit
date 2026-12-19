"""Merge group 10 (sessions): agent-sessions, sessions-nested, session-review become aliases of sessions."""
import shlex
import subprocess
import sys

import pytest
import yaml

from fieldkit import aliases as A
from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"
OLD_TO_SUB = (
    ("agent-sessions", "agent-sessions"),
    ("sessions-nested", "sessions-nested"),
    ("session-review", "session-review"),
)
REMOVED_CARDS = ("agent-sessions", "session-review")


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("card_id", REMOVED_CARDS)
def test_duplicate_sessions_cards_removed(card_id):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert card_id not in cards


@pytest.mark.parametrize("old_name,subcmd", OLD_TO_SUB)
def test_old_sessions_name_is_alias_and_runs(old_name, subcmd):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert old_name in (cards["sessions"].get("aliases") or [])
    assert subcmd in (cards["sessions"].get("modes") or {})

    pub_aliases = _load("aliases.yaml")["aliases"]
    assert old_name in pub_aliases
    assert shlex.split(pub_aliases[old_name]["run"]) == ["sessions", subcmd]

    r_old = subprocess.run(
        [sys.executable, "-m", "fieldkit", old_name, "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    r_new = subprocess.run(
        [sys.executable, "-m", "fieldkit", "sessions", subcmd, "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    assert r_old.returncode == 0, r_old.stderr
    assert r_new.returncode == 0, r_new.stderr
    assert r_old.stdout == r_new.stdout

    rc = A.main([old_name, "--show"], run=lambda argv: 1 / 0)
    assert rc == 0
