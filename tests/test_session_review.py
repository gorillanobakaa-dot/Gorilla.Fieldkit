import json
import sqlite3
import zipfile
from pathlib import Path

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
        archive.write(Path(__file__).parent / "fixtures/session-review.json", "history/conversations-001.json")
    args = ["export", "example", "--source", "chatgpt", "--chatgpt", str(path), "--out", str(tmp_path / "out.md")]
    assert review.main(args) == 0
    assert "Sample reply" in (tmp_path / "out.md").read_text()
    assert review.main(args) == 1


def test_surgical_selection_and_clipping(tmp_path, capsys):
    archive = tmp_path / "conversations.json"
    messages = {str(i): {"parent": None, "message": {"author": {"role": "user"}, "create_time": ts,
                        "content": {"parts": [body]}}} for i, (ts, body) in enumerate(
                            [(59, "before"), (60, "inside"), (120, "after")])}
    archive.write_text(json.dumps([{"id": sid, "title": "session " + sid, "project_name": project,
                                    "mapping": messages} for sid, project in [("one", "Alpha"), ("two", "Beta")]]))
    flags = ["select", "--request", "export all sessions from ChatGPT from the last minute",
             "--chatgpt", str(archive), "--as-of", "1970-01-01T00:02:00Z", "--clip", "--json"]
    assert review.main(flags + ["--name", "one", "--project", "Alpha"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in preview["sessions"]] == ["one"]
    out = tmp_path / "reports"
    assert review.main(flags + ["--into", str(out), "--limit", "1"]) == 0
    report = json.loads((out / "manifest.json").read_text())
    assert len(report["sessions"]) == len(list(out.glob("*.md"))) == 2
    for item in report["sessions"]:
        body = (out / item["file"]).read_text()
        assert "inside" in body and "before" not in body and "after" not in body
    assert review.main(flags + ["--into", str(out)]) == 1


def test_periods_and_rejected_requests():
    from fieldkit.session_selection import cutoff, instant, interpret
    now = instant("2024-02-29T12:00:00Z")
    assert cutoff("1 year", now).isoformat() == "2023-02-28T12:00:00+00:00"
    assert cutoff("10 years", now).year == 2014
    assert interpret("export the last session from Gorilla.Opencode") == (["gorilla-opencode"], None, True)
    with pytest.raises(ValueError):
        interpret("export sessions from Codex except my private project from the last week")

def test_find_and_export_name_antigravity_sessions(tmp_path, monkeypatch, capsys):
    logs = tmp_path / ".gemini/antigravity/brain/one/.system_generated/logs"
    logs.mkdir(parents=True)
    (logs / "transcript.jsonl").write_text(json.dumps(
        {"type": "USER_INPUT", "content": "<USER_REQUEST>Fix the fan curve</USER_REQUEST>"}) + "\n")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert review.main(["find", "fan curve", "--source", "antigravity"]) == 0
    assert "Fix the fan curve" in capsys.readouterr().out
    out = tmp_path / "named.md"
    assert review.main(["export", "one", "--source", "antigravity", "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("# Fix the fan curve")


def test_native_only_session_reports_the_workspace_from_its_db(tmp_path):
    def field(number, payload):
        return bytes([number << 3 | 2, len(payload)]) + payload

    root = tmp_path / ".gemini/antigravity-cli/conversations"
    root.mkdir(parents=True)
    con = sqlite3.connect(root / "demo.db")
    con.execute("CREATE TABLE trajectory_metadata_blob (id text, data blob)")
    uri = b"file:///c:/work/My%20Project"
    con.execute("INSERT INTO trajectory_metadata_blob VALUES ('main', ?)", (field(1, field(1, uri)),))
    con.commit()
    con.close()
    (root / "broken.db").write_bytes(b"not a database")
    sessions = {s.sid: s for s in review.antigravity(tmp_path)}
    assert sessions["demo"].project == "c:/work/My Project" and not sessions["demo"].available
    assert sessions["broken"].project == ""

