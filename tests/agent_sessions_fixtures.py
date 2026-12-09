"""Synthetic stores, one per coding agent, in the exact layouts the agents write. Nothing here is a real transcript.
build(home) writes all of them under a fake home and returns {agent: Fixture}. The markers tell a test which message
it is looking at: USER and ASSISTANT are dialogue; TOOL appears only in a tool call or result."""
import base64
import json
import sqlite3
import zipfile
from dataclasses import dataclass
from pathlib import Path

CODEX_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
FAKE_TOKEN = "gh" + "p_" + "A" * 24      # shaped like a token, built here so no literal sits in the repo


@dataclass
class Fixture:
    sid: str
    user: str
    assistant: str
    tool: str = ""         # "" when the format keeps no tool messages in this fixture
    kwargs: dict = None    # extra Ctx arguments (chatgpt export path, opencode database)


def mark(agent, role):
    return f"SYN-{agent}-{role}"


def _jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def claude(home):
    sid = "11111111-2222-3333-4444-555555555555"
    _jsonl(home / ".claude" / "projects" / "-syn-proj" / f"{sid}.jsonl", [
        {"type": "summary", "summary": "Synthetic Claude Code title"},
        {"type": "user", "cwd": "/syn/proj", "timestamp": "2026-01-02T03:04:05Z",
         "message": {"role": "user", "content": mark("claude", "USER") + " " + FAKE_TOKEN}},
        {"type": "assistant", "timestamp": "2026-01-02T03:04:06Z", "message": {"role": "assistant", "content": [
            {"type": "thinking", "thinking": mark("claude", "THINK")},
            {"type": "text", "text": mark("claude", "ASSISTANT")},
            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": mark("claude", "TOOL")}}]}},
        {"type": "user", "timestamp": "2026-01-02T03:04:07Z", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "tool output"}]}},
    ])
    return Fixture(sid, mark("claude", "USER"), mark("claude", "ASSISTANT"), mark("claude", "TOOL"), {})


def codex(home):
    _jsonl(home / ".codex" / "sessions" / "2026" / "01" / "02" / f"rollout-2026-01-02T03-04-05-{CODEX_ID}.jsonl", [
        {"type": "session_meta", "payload": {"id": CODEX_ID, "cwd": "/syn/codex"}},
        {"type": "response_item", "timestamp": "2026-01-02T03:04:05Z", "payload": {
            "type": "message", "role": "user", "content": [{"type": "input_text", "text": mark("codex", "USER")}]}},
        {"type": "response_item", "timestamp": "2026-01-02T03:04:06Z", "payload": {
            "type": "message", "role": "assistant", "content": [{"type": "output_text", "text": mark("codex", "ASSISTANT")}]}},
        {"type": "response_item", "timestamp": "2026-01-02T03:04:07Z", "payload": {
            "type": "function_call", "name": "shell", "arguments": json.dumps({"cmd": mark("codex", "TOOL")})}},
    ])
    return Fixture(CODEX_ID, mark("codex", "USER"), mark("codex", "ASSISTANT"), mark("codex", "TOOL"), {})


def _gemini(home, folder, agent):
    logs = home / ".gemini" / folder / "brain" / f"{agent}-conv" / ".system_generated" / "logs"
    _jsonl(logs / "transcript.jsonl", [
        {"type": "USER_INPUT", "content": mark(agent, "USER"), "created_at": "2026-01-02T03:04:05Z"},
        {"type": "PLANNER_RESPONSE", "response": mark(agent, "ASSISTANT"), "created_at": "2026-01-02T03:04:06Z"},
        {"type": "RUN_COMMAND", "tool_calls": [{"command": mark(agent, "TOOL")}]},
    ])
    return Fixture(f"{agent}-conv", mark(agent, "USER"), mark(agent, "ASSISTANT"), mark(agent, "TOOL"), {})


def antigravity(home):
    return _gemini(home, "antigravity", "antigravity")


def agy(home):
    return _gemini(home, "antigravity-cli", "agy")


def opencode(home):
    db = home / "opencode-data" / "gorilla-opencode.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE sessions(id TEXT, title TEXT, started_in TEXT, updated_at INTEGER)")
    con.execute("CREATE TABLE messages(session_id TEXT, role TEXT, created_at INTEGER, parts TEXT)")
    con.execute("INSERT INTO sessions VALUES('oc-1','Synthetic OpenCode title','/syn/oc',1767323045)")
    for role, ts, parts in (
            ("user", 1, [{"type": "text", "data": {"text": mark("gorilla-opencode", "USER")}}]),
            ("assistant", 2, [{"type": "text", "data": {"text": mark("gorilla-opencode", "ASSISTANT")}},
                              {"type": "tool_call", "data": {"cmd": mark("gorilla-opencode", "TOOL")}}])):
        con.execute("INSERT INTO messages VALUES('oc-1',?,?,?)", (role, ts, json.dumps(parts)))
    con.commit()
    con.close()
    return Fixture("oc-1", mark("gorilla-opencode", "USER"), mark("gorilla-opencode", "ASSISTANT"),
                   mark("gorilla-opencode", "TOOL"), {"database": db})


def chatgpt(home):
    path = home / "export" / "conversations.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps([{
        "id": "chat-1", "title": "Synthetic ChatGPT title", "update_time": 1767323045, "mapping": {
            "n1": {"parent": None, "message": {"author": {"role": "user"}, "create_time": 1,
                                              "content": {"parts": [mark("chatgpt", "USER")]}}},
            "n2": {"parent": "n1", "message": {"author": {"role": "assistant"}, "create_time": 2,
                                              "content": {"parts": [mark("chatgpt", "ASSISTANT")]}}}}}]), encoding="utf-8")
    return Fixture("chat-1", mark("chatgpt", "USER"), mark("chatgpt", "ASSISTANT"), "", {"chatgpt": path})


def chatgpt_zip(home):
    path = home / "export" / "export.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.write(home / "export" / "conversations.json", "conversations.json")
    return path


def app_data(home, platform):
    """Where VS Code style apps keep their User/ folder on that system."""
    if platform.startswith("win"):
        return home / "AppData" / "Roaming"
    return home / "Library" / "Application Support" if platform == "darwin" else home / ".config"


def kiro(home, platform="linux"):
    """Kiro IDE: workspace-sessions/<base64 of the workspace>/<id>.json with sessions.json, and a state.vscdb."""
    root = app_data(home, platform) / "Kiro" / "User" / "globalStorage"
    folder = root / "kiro.kiroagent" / "workspace-sessions" / base64.b64encode(b"/syn/kiro-ws").decode()
    folder.mkdir(parents=True)
    (folder / "sessions.json").write_text(json.dumps([{"sessionId": "kiro-1", "title": "Synthetic Kiro title",
                                                       "dateCreated": "1767323045000"}]), encoding="utf-8")
    (folder / "kiro-1.json").write_text(json.dumps({"history": [
        {"message": {"role": "user", "content": mark("kiro", "USER")}},
        {"message": {"role": "assistant", "content": [
            {"type": "text", "text": mark("kiro", "ASSISTANT")},
            {"type": "tool_use", "name": "readFile", "input": {"path": mark("kiro", "TOOL")}}]}}]}), encoding="utf-8")
    cli = home / ".kiro" / "sessions" / "0123456789abcdef" / "sess_syn-cli-1"     # Kiro CLI v3 layout
    cli.mkdir(parents=True)
    (cli / "session.json").write_text(json.dumps({"id": "sess_syn-cli-1", "title": "Synthetic Kiro CLI title",
                                                  "workspacePaths": ["/syn/kiro-cli"], "createdAt": "2026-01-02T03:04:05Z",
                                                  "lastModifiedAt": "2026-01-02T03:04:09Z"}), encoding="utf-8")
    _jsonl(cli / "messages.jsonl", [
        {"id": "1", "timestamp": "2026-01-02T03:04:05Z", "payload": {"type": "turn_start", "turnId": "t"}},
        {"id": "2", "timestamp": "2026-01-02T03:04:06Z", "payload": {"type": "user", "content": mark("kiro", "CLIUSER")}},
        {"id": "3", "timestamp": "2026-01-02T03:04:07Z", "payload": {"type": "assistant", "content": mark("kiro", "CLIASSISTANT")}},
        {"id": "4", "timestamp": "2026-01-02T03:04:08Z", "payload": {"type": "tool_call", "toolName": "shell",
                                                                     "args": {"cmd": mark("kiro", "CLITOOL")}}}])
    con = sqlite3.connect(root / "state.vscdb")
    con.execute("CREATE TABLE ItemTable(key TEXT UNIQUE, value BLOB)")
    con.execute("INSERT INTO ItemTable VALUES('kiro.chat.history', ?)", (json.dumps(
        [{"role": "user", "content": mark("kiro", "DBUSER")}, {"role": "assistant", "content": mark("kiro", "DBASSISTANT")}]),))
    con.execute("INSERT INTO ItemTable VALUES('workbench.colorTheme', 'dark')")
    con.commit()
    con.close()
    return Fixture("kiro-1", mark("kiro", "USER"), mark("kiro", "ASSISTANT"), mark("kiro", "TOOL"), {})


def bob(home):
    """IBM Bob: ~/.bob/db/bob.db (tasks + messages with data JSON), the layout the VAIO exporter confirmed."""
    db = home / ".bob" / "db" / "bob.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE tasks(id TEXT, title TEXT, status TEXT, created_at INTEGER, updated_at INTEGER, directory TEXT)")
    con.execute("CREATE TABLE messages(id INTEGER PRIMARY KEY, task_id TEXT, role TEXT, data TEXT, created_at INTEGER)")
    con.execute("INSERT INTO tasks VALUES('bob-1','Synthetic Bob title','done',1767323045000,1767323046000,'/syn/bob')")
    rows = [("user", {"role": "user", "content": mark("bob", "USER")}),
            ("assistant", {"role": "assistant", "content": mark("bob", "ASSISTANT"), "reasoning": mark("bob", "THINK"),
                           "toolCalls": [{"id": "c1", "name": "read_file", "arguments": {"path": mark("bob", "TOOL")}}]}),
            ("tool", {"role": "tool", "content": "tool output", "toolUsage": {"signature": {
                "id": "c1", "name": "read_file", "arguments": {"path": mark("bob", "TOOLRESULT")}}}})]
    for index, (role, data) in enumerate(rows, 1):
        con.execute("INSERT INTO messages(task_id,role,data,created_at) VALUES('bob-1',?,?,?)",
                    (role, json.dumps(data), 1767323045000 + index))
    con.commit()
    con.close()
    return Fixture("bob-1", mark("bob", "USER"), mark("bob", "ASSISTANT"), mark("bob", "TOOL"), {})


BUILDERS = {"claude": claude, "codex": codex, "antigravity": antigravity, "agy": agy, "gorilla-opencode": opencode,
            "kiro": kiro, "bob": bob, "chatgpt": chatgpt}


def build(home, platform="linux"):
    home = Path(home)
    return {agent: (builder(home, platform) if agent == "kiro" else builder(home)) for agent, builder in BUILDERS.items()}
