"""An answer to a person: the result and at most four short points (owner, 2026-12-24; Cowan, 2001)."""
import json

import pytest

from fieldkit.autopilot import replysize, room

SHORT = "It works.\n\n- one\n- two\n- three\n- four"
WALL = "Here is all of it.\n\n" + "\n".join(f"{i}. point number {i}" for i in range(1, 10))


@pytest.mark.parametrize("text,told", [
    ("", False), (SHORT, False), (SHORT + "\n- five", True), (WALL, True), ("word " * 120, False), ("word " * 121, True),
    ("a\n\nb\n\nc\n\nd", False), ("a\n\nb\n\nc\n\nd\n\ne", True),
    ("Copy this:\n```powershell\n" + "cd x\n" * 200 + "```", False)])
def test_four_points_and_a_command_to_copy_is_not_counted(text, told):
    assert bool(replysize.advice(text)) == told


def _call(tmp_path, answer, prompt):
    f = tmp_path / "s.jsonl"
    f.write_text(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "text", "text": answer}]}}) + "\n", encoding="utf-8")
    return {"transcript_path": str(f), "prompt": prompt, "session_id": "s"}


def test_the_agent_is_told_when_a_person_writes_after_a_wall_of_text(tmp_path):
    said = replysize.note(_call(tmp_path, WALL, "and now?"), "UserPromptSubmit")
    assert "9 points" in said and "at most 4" in said


@pytest.mark.parametrize("answer,prompt,event", [
    (SHORT, "and now?", "UserPromptSubmit"), (WALL, "and now?", "PreToolUse"),
    (WALL, "<task-notification> done", "UserPromptSubmit"),
    (WALL, "Another Claude session sent a message:\n<x>", "UserPromptSubmit"), (WALL, "", "UserPromptSubmit")])
def test_nothing_is_said_to_a_short_answer_or_when_no_person_reads(tmp_path, answer, prompt, event):
    assert replysize.note(_call(tmp_path, answer, prompt), event) == ""


def test_a_transcript_that_cannot_be_read_never_breaks_the_hook():
    assert replysize.note({"prompt": "and now?"}, "UserPromptSubmit") == ""


def test_the_hook_that_runs_when_a_person_writes_carries_it(monkeypatch):
    monkeypatch.setattr(replysize, "note", lambda call, event: "REPLY SIZE: said")
    assert "REPLY SIZE: said" in room._context({"prompt": "and now?"}, "UserPromptSubmit")
