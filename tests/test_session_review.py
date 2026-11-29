import json
import sqlite3
import zipfile

import pytest

from fieldkit import session_review as review


@pytest.mark.parametrize("source,folder", [("antigravity", "antigravity"), ("agy", "antigravity-cli")])
def test_antigravity_prefers_full_log(tmp_path, source, folder):
    logs = tmp_path / ".gemini" / folder / "brain/demo/.system_generated/logs"
    logs.mkdir(parents=True)
    for name, value in [("transcript", "compact"), ("transcript_full", "full")]:
        (logs / (name + ".jsonl")).write_text(json.dumps({"type": "PLANNER_RESPONSE", "response": value}))
    session, = review.antigravity(tmp_path)
    assert session.source == source
    assert "full" in review.render(session)


def test_native_only(tmp_path):
    root = tmp_path / ".gemini/antigravity-cli/conversations"
    root.mkdir(parents=True)
    (root / "demo.db").touch()
    session, = review.antigravity(tmp_path)
    with pytest.raises(ValueError, match="no readable"):
        review.render(session)


def test_codex_archived(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    sid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    archive = tmp_path / "archived_sessions"
    archive.mkdir()
    path = archive / f"rollout-2026-10-10T10-10-10-{sid}.jsonl"
    path.write_text(json.dumps({"type": "response_item", "payload": {"type": "message", "role": "user",
                                "content": [{"type": "input_text", "text": "archived message"}]}}))
    assert review.main(["find", "archived message", "--text", "--source", "codex"]) == 0
    assert sid in capsys.readouterr().out
    out = tmp_path / "out.md"
    assert review.main(["export", sid, "--source", "codex", "--out", str(out)]) == 0
    assert "archived message" in out.read_text()


def test_opencode_selected_session(tmp_path):
    db = tmp_path / "sessions.db"
    with sqlite3.connect(db) as con:
        con.executescript("create table sessions(id,title); create table messages(session_id,role,created_at,parts);"
                          "insert into sessions values ('first','First'),('second','Second');")
        for sid in ("first", "second"):
            con.execute("insert into messages values (?, 'assistant', 100, ?)", (sid, json.dumps([
                {"type": "text", "data": {"text": f"message from {sid}"}}])))
    out = tmp_path / "review.md"
    assert review.main(["export", "first", "--source", "gorilla-opencode", "--database", str(db),
                        "--out", str(out)]) == 0
    assert "message from first" in out.read_text() and "message from second" not in out.read_text()


def test_chatgpt_shards_and_existing_output(tmp_path):
    path = tmp_path / "export.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("history/conversations-001.json", json.dumps([{"id": "demo", "mapping": {
            "n": {"message": {"author": {"role": "assistant"}, "content": {"parts": ["hello"]}}}}}]))
    args = ["export", "demo", "--source", "chatgpt", "--chatgpt", str(path), "--out", str(tmp_path / "out.md")]
    assert review.main(args) == 0
    assert "hello" in (tmp_path / "out.md").read_text()
    assert review.main(args) == 1
