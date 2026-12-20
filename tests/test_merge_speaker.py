"""Merge group 4 (speaker): speaker-loudness-fix and speaker-loudness-status become aliases of audio."""
import shlex
import subprocess
import sys

import pytest
import yaml

from fieldkit import aliases as A
from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"
OLD_TO_SUB = (
    ("speaker-loudness-fix", "loudness-fix"),
    ("speaker-loudness-status", "loudness-status"),
)


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("old_name,subcmd", OLD_TO_SUB)
def test_old_speaker_name_is_alias_and_card_collapsed(old_name, subcmd):
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert old_name not in cards
    assert old_name in (cards["fieldkit-audio"].get("aliases") or [])
    assert subcmd in (cards["fieldkit-audio"].get("modes") or {})

    pub_aliases = _load("aliases.yaml")["aliases"]
    assert old_name in pub_aliases
    assert shlex.split(pub_aliases[old_name]["run"]) == ["audio", subcmd]


@pytest.mark.parametrize("old_name,subcmd", OLD_TO_SUB)
def test_old_speaker_name_runs_and_matches_audio_subcommand(old_name, subcmd):
    r_old = subprocess.run(
        [sys.executable, "-m", "fieldkit", old_name, "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    r_new = subprocess.run(
        [sys.executable, "-m", "fieldkit", "audio", subcmd, "--help"],
        capture_output=True, text=True, timeout=60, cwd=settings.ROOT,
    )
    assert r_old.returncode == 0, r_old.stderr
    assert r_new.returncode == 0, r_new.stderr
    assert r_old.stdout == r_new.stdout

    rc = A.main([old_name, "--show"], run=lambda argv: 1 / 0)
    assert rc == 0
