"""P106 / I-98: computer-use is refused while the owner is at the keyboard; every other tool passes."""
from pathlib import Path

import pytest

from fieldkit.autopilot import room, toolrouter as tr
from fieldkit.lifecycle import screenguard as sg


@pytest.fixture(autouse=True)
def _flag(tmp_path, monkeypatch):
    monkeypatch.setattr(sg, "flag_path", lambda: tmp_path / "OWNER_AWAY.json")
    return tmp_path


def call(tool, **ti):
    return {"tool_name": tool, "cwd": ".", "session_id": "s1", "tool_input": ti}


def decision(c):
    return ((tr.verdict(c) or {}).get("hookSpecificOutput") or {}).get("permissionDecision")


def test_computer_use_is_denied_when_owner_present():
    v = tr.verdict(call("mcp__computer-use__screenshot"))
    assert v["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "SCREEN GUARD" in v["hookSpecificOutput"]["permissionDecisionReason"]


def test_computer_use_passes_when_owner_away():
    sg.set_away("owner asleep")
    assert decision(call("mcp__computer-use__screenshot")) is None


def test_back_closes_it_again():
    sg.set_away("x")
    sg.set_back()
    assert decision(call("mcp__computer-use__screenshot")) == "deny"


def test_broken_flag_means_owner_present(_flag):
    (_flag / "OWNER_AWAY.json").write_text("{not json", encoding="utf-8")
    assert sg.refusal(call("mcp__computer-use__screenshot"))


@pytest.mark.parametrize("c", [call("Bash", command="echo hi"), call("Read", file_path="a.txt")])
def test_other_tools_are_never_blocked(c):
    assert sg.refusal(c) is None
    assert tr._screen(c) is None


def test_a_headless_bash_call_is_not_denied():
    assert decision(call("Bash", command="git status")) is None


def test_room_logs_computer_use():
    assert room.classify(call("mcp__computer-use__screenshot"))[0] == "screen"


def test_hook_matcher_covers_computer_use():
    assert "mcp__computer-use__.*" in room.TOOL_MATCH.split("|")


def test_gate_has_its_row_in_gates_yaml():
    text = (Path(tr.__file__).parent / "gates.yaml").read_text(encoding="utf-8")
    assert "id: screen-guard," in text


def test_a_flag_that_is_not_away_true_keeps_the_screen_closed(_flag):
    (_flag / "OWNER_AWAY.json").write_text('{"away": false}', encoding="utf-8")
    assert sg.refusal(call("mcp__computer-use__screenshot"))


def test_screen_command_is_wired():
    import subprocess, sys
    r = subprocess.run([sys.executable, "-m", "fieldkit", "screen", "status"], capture_output=True, text=True)
    assert r.returncode == 0 and "owner" in r.stdout
