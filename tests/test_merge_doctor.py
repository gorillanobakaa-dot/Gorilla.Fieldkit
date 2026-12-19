"""Merge group 3 (doctor): core-doctor becomes an alias of doctor."""
import shlex
import subprocess
import sys

import yaml

from fieldkit import aliases as A
from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


def test_core_doctor_is_alias_and_card_collapsed():
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert "core-doctor" not in cards
    assert "core-doctor" in (cards["doctor"].get("aliases") or [])

    pub_aliases = _load("aliases.yaml")["aliases"]
    assert "core-doctor" in pub_aliases
    assert shlex.split(pub_aliases["core-doctor"]["run"]) == ["doctor"]


def test_core_doctor_runs_and_matches_doctor():
    r_old = subprocess.run(
        [sys.executable, "-m", "fieldkit", "core-doctor", "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    r_new = subprocess.run(
        [sys.executable, "-m", "fieldkit", "doctor", "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    assert r_old.returncode == 0, r_old.stderr
    assert r_new.returncode == 0, r_new.stderr
    assert r_old.stdout == r_new.stdout

    rc = A.main(["core-doctor", "--show"], run=lambda argv: 1 / 0)
    assert rc == 0
