"""G14.77 / I-79: a live `fieldkit models allow` is the owner's answer; task start never calls it a MISMATCH."""
import pytest

from fieldkit.lifecycle import modelexception as me
from fieldkit.lifecycle import session_choice as sc

CMD = "fieldkit task start B.md --agent claude --model claude-opus-5-5 --thinking high"


@pytest.fixture(autouse=True)
def _choice(monkeypatch):
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.setattr(sc, "current", lambda sid: {"agent": "claude", "model": "sonnet", "thinking": "medium"})


def test_allowed_model_is_not_a_mismatch(monkeypatch):
    monkeypatch.setattr(me, "active", lambda m, now=None: {"until": "2027-01-11"} if "opus" in m else None)
    monkeypatch.setattr(me, "standing", lambda now=None: {"agent": "claude", "model": "claude-opus-5-5"})
    assert sc.command_refusal(CMD, "s") is None


def test_without_allow_mismatch_stands(monkeypatch):
    monkeypatch.setattr(me, "active", lambda m, now=None: None)
    assert "MISMATCH" in sc.command_refusal(CMD, "s")


def test_allow_for_other_agent_does_not_cover(monkeypatch):
    monkeypatch.setattr(me, "active", lambda m, now=None: {"until": "x"})
    monkeypatch.setattr(me, "standing", lambda now=None: {"agent": "codex"})
    assert "MISMATCH" in sc.command_refusal(CMD, "s")
