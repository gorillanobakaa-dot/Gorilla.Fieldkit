"""G14.94: explicit --agent/--model/--thinking after `--again WHY` are read, whatever the WHY text holds (P78: and a
within-ceiling pick passes; the session's recorded model is not an input)."""
import pytest

from fieldkit.lifecycle import session_choice as sc

FLAGS = " --agent claude --model sonnet --thinking medium"


@pytest.fixture(autouse=True)
def _choice(monkeypatch):
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)


@pytest.mark.parametrize("why", [
    '"Zero restart of an emergency job"',
    '"Zero\'s restart; again && more | text"',
    '"said \\"no; stop\\" ok"',
    "bare",
])
def test_flags_after_again_are_accepted(why):
    assert sc.command_refusal(f"fieldkit task start B.md --again {why}{FLAGS}", "s") is None


def test_flags_hidden_in_the_why_text_are_not_read():
    assert sc.command_refusal('fieldkit task start B.md --again "why --model claude-fable-5-2"', "s") is None
