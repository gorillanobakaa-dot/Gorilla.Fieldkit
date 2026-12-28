import json

from fieldkit.autopilot import answerfirst, hardlines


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
