"""Row 74: an Antigravity answer that hands the owner a command is sent back once."""
import json
import time

import pytest

from fieldkit.antigravity import hooks


@pytest.mark.parametrize("text,want", [
    ("Please run `git pull` now.", True), ("Rulează `fieldkit sync` în PowerShell.", True),
    ("You can run the following:\\n```\\nmake\\n```", True), ("I ran `git pull`; it is up to date.", False),
    ("Please run the numbers past the team.", False), ("Parked with `fieldkit inbox add`; you can run it later.", False),
])
def test_only_a_handed_over_command_counts(text, want):
    assert hooks.asks_owner_to_run(text) is want


def test_the_stop_is_sent_back_once(tmp_path):
    path = tmp_path / "transcript.jsonl"
    path.write_text(json.dumps({"type": "PLANNER_RESPONSE", "content": "Please run `git pull`."}) + "\n",
                    encoding="utf-8")
    payload = {"conversationId": f"ask-{tmp_path.name}-{time.time_ns()}", "transcriptPath": str(path)}
    assert "RUN IT YOURSELF" in hooks.stop_hook(payload, home=tmp_path)["reason"]
    assert hooks.stop_hook(dict(payload, continuationActive=True), home=tmp_path) == {}


def test_a_conversation_that_handed_over_ends_without_a_word(tmp_path, monkeypatch):
    path = tmp_path / "transcript.jsonl"
    path.write_text(json.dumps({"type": "PLANNER_RESPONSE", "content": "Please run `git pull`."}) + "\n", encoding="utf-8")
    monkeypatch.setattr(hooks, "_is_rotated", lambda conv: conv == "gone")
    say = lambda conv: hooks.stop_hook({"conversationId": conv, "transcriptPath": str(path)}, home=tmp_path)  # noqa: E731
    assert say("gone") == {} and "RUN IT YOURSELF" in say("here")["reason"]
