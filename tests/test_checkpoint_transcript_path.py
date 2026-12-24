"""G19.5: the transcript path is kept in the checkpoint: the projects folder is walked once, not at every resume."""
from fieldkit.autopilot import budget, checkpoint as ck


def test_walk_once(tmp_path, monkeypatch):
    t = tmp_path / "proj" / "S1.jsonl"
    t.parent.mkdir()
    t.write_text("{}", encoding="utf-8")
    walks = []
    monkeypatch.setattr(ck, "find_transcript", lambda sid: walks.append(sid) or t)
    monkeypatch.setattr(budget, "transcript_summary", lambda p: {"context_last": 42})
    cp = {}
    assert ck.session_context("S1", cp=cp) == 42 and cp["transcript"] == str(t)
    assert ck.session_context("S1", cp=cp) == 42
    assert walks == ["S1"]
    assert ck.session_context("S2", cp=cp) == 42 and walks == ["S1", "S2"]
