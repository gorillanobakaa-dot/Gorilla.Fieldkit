"""G14.94: explicit --agent/--model/--thinking after `--again WHY` are read, whatever the WHY text holds."""
import pytest

from fieldkit.lifecycle import session_choice as sc

FLAGS = " --agent claude --model sonnet --thinking medium"


@pytest.fixture(autouse=True)
def _choice(monkeypatch):
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.setattr(sc, "current", lambda sid: {"agent": "claude", "model": "sonnet", "thinking": "medium"})


@pytest.mark.parametrize("why", [
    '"Zero restart of an emergency job"',
    '"Zero\'s restart; again && more | text"',
    '"said \\"no; stop\\" ok"',
    "bare",
])
def test_flags_after_again_are_accepted(why):
    assert sc.command_refusal(f"fieldkit task start B.md --again {why}{FLAGS}", "s") is None


def test_missing_flags_after_again_still_refused():
    assert sc.command_refusal('fieldkit task start B.md --again "why; more"', "s")
