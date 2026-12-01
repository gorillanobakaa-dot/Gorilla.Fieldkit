"""Row 72: a stop leaves a redacted copy of the session in Desktop/Review."""
import json

from fieldkit.antigravity import hooks


def transcript(tmp_path, text):
    path = tmp_path / "transcript.jsonl"
    path.write_text(json.dumps({"type": "PLANNER_RESPONSE", "content": text}) + "\n", encoding="utf-8")
    return path


def test_a_stop_exports_the_session_and_a_second_stop_rewrites_it(tmp_path):
    (tmp_path / "Desktop").mkdir()
    for text in ("first answer", "second answer"):
        payload = {"conversationId": "abc-1", "transcriptPath": str(transcript(tmp_path, text))}
        hooks._export_for_review(payload, tmp_path)
        [out] = (tmp_path / "Desktop" / "Review").glob("*")
        assert out.name == "antigravity-abc-1.md" and text in out.read_text(encoding="utf-8")


def test_no_desktop_or_a_missing_transcript_writes_nothing(tmp_path):
    hooks._export_for_review({"conversationId": "a", "transcriptPath": str(transcript(tmp_path, "x"))}, tmp_path)
    (tmp_path / "Desktop").mkdir()
    hooks._export_for_review({"conversationId": "a", "transcriptPath": str(tmp_path / "no.jsonl")}, tmp_path)
    assert not (tmp_path / "Desktop" / "Review").exists()
