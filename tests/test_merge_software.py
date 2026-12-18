"""Merge group 13 (software): programs becomes an alias of software."""
import shlex
import subprocess
import sys

import yaml

from fieldkit import aliases as A
from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


def test_duplicate_programs_card_removed():
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert "programs" not in cards


def test_old_programs_name_is_alias_and_runs():
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert "programs" in (cards["software"].get("aliases") or [])
    assert "programs" in (cards["software"].get("modes") or {})

    pub_aliases = _load("aliases.yaml")["aliases"]
    assert "programs" in pub_aliases
    assert shlex.split(pub_aliases["programs"]["run"]) == ["software", "programs"]

    r_old = subprocess.run(
        [sys.executable, "-m", "fieldkit", "programs", "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    r_new = subprocess.run(
        [sys.executable, "-m", "fieldkit", "software", "programs", "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    assert r_old.returncode == 0, r_old.stderr
    assert r_new.returncode == 0, r_new.stderr
    assert r_old.stdout == r_new.stdout

    rc = A.main(["programs", "--show"], run=lambda argv: 1 / 0)
    assert rc == 0
