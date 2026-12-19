"""P78: a live `fieldkit models allow` only RAISES the ceiling; it never selects a model."""
import pytest

from fieldkit.lifecycle import modelexception as me
from fieldkit.lifecycle import session_choice as sc

FABLE = "fieldkit task start B.md --agent claude --model claude-fable-5-2 --thinking high"
SONNET = "fieldkit task start B.md --model sonnet"


@pytest.fixture(autouse=True)
def _choice(monkeypatch):
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)


def test_sonnet_is_not_refused_with_a_live_opus_grant(monkeypatch):
    monkeypatch.setattr(me, "active", lambda m, now=None: {"until": "2027-01-11"} if "opus" in m else None)
    monkeypatch.setattr(me, "standing", lambda now=None: {"agent": "claude", "model": "claude-opus-5-5"})
    assert sc.command_refusal(SONNET, "s") is None


def test_fable_without_a_grant_is_refused_naming_the_cheaper_choice(monkeypatch):
    monkeypatch.setattr(me, "active", lambda m, now=None: None)
    r = sc.command_refusal(FABLE, "s")
    assert r and "REFUSED" in r


def test_fable_with_a_grant_passes(monkeypatch):
    monkeypatch.setattr(me, "active", lambda m, now=None: {"until": "x"})
    assert sc.command_refusal(FABLE, "s") is None
