import json

import pytest

from fieldkit.autopilot import answerfirst, hardlines

@pytest.fixture(autouse=True)
def _a_person_is_there(monkeypatch):
    """The tests stand for a person at the screen, also when a background job runs them."""
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)


def _line(kind):
    if kind == "text":
        return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Here."}]}}
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Bash"}]}}


def _write(path, kinds):
    path.write_text("\n".join(json.dumps(_line(k)) for k in kinds) + "\n", encoding="utf-8")


def _call(tp, prompt="which models are in use?"):
    return {"session_id": "s1", "transcript_path": str(tp), "prompt": prompt}


def test_second_tool_call_is_refused_until_words_are_written(tmp_path, monkeypatch):
    monkeypatch.setattr(hardlines, "STATE", tmp_path / "state")
    tp = tmp_path / "t.jsonl"
    _write(tp, ["tool"])
    call = _call(tp)
    answerfirst.mark(call, "UserPromptSubmit")
    assert (tmp_path / "state" / "answerfirst" / "s1.json").exists()      # the case is there
    assert answerfirst.refusal(call) == ""                                # one look-up is allowed
    assert "Answer the person now, then go on" in answerfirst.refusal(call)
    with open(tp, "a", encoding="utf-8") as f:
        f.write(json.dumps(_line("text")) + "\n")
    assert answerfirst.refusal(call) == ""                                # words written: free again
    assert answerfirst.refusal(call) == ""


def test_a_message_after_words_marks_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(hardlines, "STATE", tmp_path / "state")
    tp = tmp_path / "t.jsonl"
    _write(tp, ["tool", "text"])
    answerfirst.mark(_call(tp), "UserPromptSubmit")
    assert answerfirst.refusal(_call(tp)) == ""
    assert answerfirst.refusal(_call(tp)) == ""


def test_the_prompt_hook_calls_the_mark():
    from pathlib import Path
    import fieldkit.autopilot.room as room
    assert "answerfirst.mark(call, event)" in Path(room.__file__).read_text(encoding="utf-8")


def test_the_tool_router_refuses_the_second_call_through_its_gate(tmp_path, monkeypatch):
    from pathlib import Path
    from fieldkit.autopilot import toolrouter
    monkeypatch.setattr(hardlines, "STATE", tmp_path / "state")
    tp = tmp_path / "t.jsonl"
    _write(tp, ["tool"])
    call = _call(tp)
    assert "answer-first" in [name for name, _ in toolrouter.GATES]              # the gate is in the chain
    rows = Path(toolrouter.__file__).with_name("gates.yaml").read_text(encoding="utf-8")
    assert "{id: answer-first, class: workflow" in rows                           # and its row is in gates.yaml
    answerfirst.mark(call, "UserPromptSubmit")
    assert toolrouter._answer_first(call) is None                                  # one look-up is allowed
    why = toolrouter._answer_first(call)
    assert why and "Answer the person now, then go on" in why                     # the second call is refused in words


def test_the_override_command_passes_while_the_gate_is_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(hardlines, "STATE", tmp_path / "state")
    tp = tmp_path / "t.jsonl"
    _write(tp, ["tool"])
    call = _call(tp)
    answerfirst.mark(call, "UserPromptSubmit")
    answerfirst.refusal(call)
    assert "Answer the person now" in answerfirst.refusal(call)           # the gate is closed
    own = dict(call, tool_input={"command": "fieldkit override answer-first --why x"})
    assert answerfirst.refusal(own) == ""
    assert answerfirst.refusal(call) == ""                                # and the gate is lifted


def test_g19_485_waits_measures_minutes_from_a_midwork_question_to_words(tmp_path):
    from fieldkit.autopilot import answerfirst
    rows = [
        {"type": "assistant", "timestamp": "2026-12-28T00:50:00Z", "message": {"content": [{"type": "tool_use"}]}},
        {"type": "user", "timestamp": "2026-12-28T00:53:00Z", "message": {"content": "which models?"}},
        {"type": "assistant", "timestamp": "2026-12-28T01:05:00Z", "message": {"content": [{"type": "text", "text": "Sonnet"}]}},
    ]
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert answerfirst.waits(p) == [12.0]


def test_g19_485_waits_ignores_a_message_that_follows_words(tmp_path):
    from fieldkit.autopilot import answerfirst
    rows = [
        {"type": "assistant", "timestamp": "2026-12-28T00:50:00Z", "message": {"content": [{"type": "text", "text": "done"}]}},
        {"type": "user", "timestamp": "2026-12-28T00:53:00Z", "message": {"content": "next?"}},
        {"type": "assistant", "timestamp": "2026-12-28T01:05:00Z", "message": {"content": [{"type": "text", "text": "ok"}]}},
    ]
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert answerfirst.waits(p) == []


def _thought(words):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "thinking", "thinking": words, "signature": "x"}]}}


def _asked(tmp_path, monkeypatch):
    """A question that arrived mid-work, its one look-up used: the gate is closed."""
    monkeypatch.setattr(hardlines, "STATE", tmp_path / "state")
    tp = tmp_path / "t.jsonl"
    _write(tp, ["tool"])
    call = _call(tp, "care este statusul?")
    answerfirst.mark(call, "UserPromptSubmit")
    answerfirst.refusal(call)
    assert "Answer the person now" in answerfirst.refusal(call)
    return tp, call


def test_an_answer_shown_as_a_note_before_the_tool_call_opens_the_gate(tmp_path, monkeypatch):
    """2026-12-31 11:09: the status was answered on the screen, stored as a thinking block with words; four calls refused."""
    tp, call = _asked(tmp_path, monkeypatch)
    with open(tp, "a", encoding="utf-8") as f:
        f.write(json.dumps(_thought("Version 0.12.8 is not published yet; I am working on it now.")) + "\n")
    assert answerfirst.refusal(call) == ""


def test_hidden_reasoning_is_no_answer(tmp_path, monkeypatch):
    tp, call = _asked(tmp_path, monkeypatch)
    with open(tp, "a", encoding="utf-8") as f:
        f.write(json.dumps(_thought("")) + "\n")
    assert "Answer the person now" in answerfirst.refusal(call)


def test_a_background_job_has_no_person_waiting(tmp_path, monkeypatch):
    for name in ("FIELDKIT_JOB_DIR", "FIELDKIT_AUTOPILOT"):
        with monkeypatch.context() as m:
            m.setattr(hardlines, "STATE", tmp_path / name)
            m.setenv(name, "1")
            tp = tmp_path / "t.jsonl"
            _write(tp, ["tool"])
            answerfirst.mark(_call(tp), "UserPromptSubmit")
            assert not (tmp_path / name / "answerfirst").exists()
