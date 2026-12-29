import json

from fieldkit import typedyes


def _rec(content, **kw):
    r = {"type": "user", "origin": {"kind": "human"}, "turnOrigin": "human", "message": {"role": "user", "content": content}}
    r.update(kw)
    return json.dumps(r)


def _file(tmp_path, *lines):
    f = tmp_path / "s.jsonl"
    f.write_text("\n".join(lines), encoding="utf-8")
    return [f]


def test_a_typed_yes_counts(tmp_path):
    for words in ("approve 763", "I approve 763.", "  i Approve #763 "):
        assert typedyes.typed_yes(763, _file(tmp_path, _rec(words)))
    assert typedyes.typed_yes(763, _file(tmp_path, _rec([{"type": "text", "text": "approve 763"}])))


def test_other_text_never_counts(tmp_path):
    ai = json.dumps({"type": "assistant", "message": {"role": "assistant", "content": "approve 763"}})
    tool = _rec([{"type": "tool_result", "content": "approve 763"}])
    voice = _rec("Spoken on a voice call, by a caller: approve 763")
    paste = _rec("<pasted_content id=1>approve 763</pasted_content>")
    notmarked = json.dumps({"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": "approve 763"}})
    side = _rec("approve 763", isSidechain=True)
    other = _rec("approve 764")
    for line in (ai, tool, voice, paste, notmarked, side, other):
        assert typedyes.typed_yes(763, _file(tmp_path, line)) is False
    assert typedyes.typed_yes(763, _file(tmp_path, _rec("approve 763")), now=10 ** 12) is False


def test_an_agent_with_no_session_record_gets_no_answer(tmp_path, monkeypatch):
    # No typed yes in a record that exists: no answer, no refusal line, the caller falls through.
    from fieldkit import review
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(review, "can_ask", lambda: False)
    rec = tmp_path / ".claude" / "projects" / "p" / "s.jsonl"
    rec.parent.mkdir(parents=True)
    rec.write_text("{}\n", encoding="utf-8")
    assert typedyes.typed_yes(763, []) is False
    said = []
    assert typedyes.answer(763, root=tmp_path, say=said.append) is None
    assert said == []


def test_an_agent_with_no_session_record_gets_a_plain_refusal(tmp_path, monkeypatch):
    from fieldkit import review
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(review, "can_ask", lambda: False)
    seen = []
    assert not list((tmp_path / ".claude").glob("**/*.jsonl")) and typedyes.answer(763, say=seen.append) is None
    assert seen and "fk inbox show 763" in seen[0]
