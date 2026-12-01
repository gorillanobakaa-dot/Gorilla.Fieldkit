"""P18: every other guard also says one line and one command; the decision is not touched."""
import io
import json

import pytest

from fieldkit.autopilot import say, shell_hook, toolrouter as tr

CALL = {"session_id": "abc-123", "tool_input": {"command": "rm -rf C:/x/y"}}


@pytest.mark.parametrize("why,tag,command", [
    ("GROUND CLAIM (fieldkit zero): REFUSED C:/r/a.py: held by W1. You are station X.", "GROUND CLAIM", "zero send"),
    ("SESSION ROTATION STOP (fieldkit rotate, R1): this session is over the ROTATE line.", "SESSION ROTATION STOP",
     "rotate handover --session abc-123"),
    ("SESSION ROTATION STOP (unknown state): the rotate mark is missing.", "SESSION ROTATION STOP", "rotate check"),
    ("CIRCUIT BREAKER (L2, repeated call): this exact Bash call", "CIRCUIT BREAKER", "rotate handover"),
    ("ARCHIVE REFUSED (SITREP): none shown. Do this.", "ARCHIVE REFUSED", "sitrep gather"),
    ("HARD LINE 2: deleting or discarding work outside the scratch folders; move it", "HARD LINE 2",
     "size recycle C:/x/y"),
    ("HARD LINE 5: a credential file is never read or written by a model", "HARD LINE 5", "inbox add"),
])
def test_one_line_and_one_command(why, tag, command):
    lines = say.guard_line(why, CALL).splitlines()
    assert len(lines) == 2 and lines[0].startswith(tag + ": ") and lines[0].endswith("Copy this:")
    assert command in lines[1]


def test_other_text_is_left_alone():
    for why in ("TOOL ROUTER: x (y). Copy this:", "ARCHIVE REFUSED (fieldkit permanence): lost work: a, b"):
        assert say.guard_line(why) == why


def test_a_refused_call_stays_refused_in_both_hooks(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(tr, "verdict", lambda c: tr._deny("CIRCUIT BREAKER (L2, repeated call): again"))
    tr.hook(io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": "x"}})))
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and len(out["permissionDecisionReason"].splitlines()) == 2
    from fieldkit.autopilot import hardlines
    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "STOP")
    decision, why = shell_hook.verdict("git push origin x")
    assert decision == "deny" and why.startswith("HARD LINE")
