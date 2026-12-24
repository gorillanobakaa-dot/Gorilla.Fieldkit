"""One adapter per coding agent, all the same interface, none of them the default:

    agent                 the name used in --agent
    stores(ctx)           [(label, path)] where this system keeps the agent's sessions (present or not)
    discover(ctx)         Session records found in them; an absent store returns nothing
    messages(ctx, s)      Message records of one session

Stores are read, never written; a database is copied (with its -wal and -shm) before it is opened, a JSONL file is
read from a bounded head for the listing and from a private copy for the full text."""
from __future__ import annotations

import base64
import binascii
import json
from pathlib import Path

from fieldkit import session_review as review
from fieldkit.capture.session_history import codex_id

from .core import (Message, Session, block_messages, first, history_messages, iso, jsonl, load_json, mtime_iso,
                   pretty, sqlite_rows, text_of, vscdb_messages, vscdb_sessions)
from fieldkit.core.settings import load_yaml

HEAD = 256 * 1024          # bytes of a transcript read for the listing (title, project)


class Adapter:
    agent = ""
    label = ""

    def stores(self, ctx):
        return []

    def discover(self, ctx):
        return iter(())

    def messages(self, ctx, session):
        raise NotImplementedError


def _dig(record, dotted):
    for part in dotted.split("."):
        record = record.get(part) if isinstance(record, dict) else None
    return record


def app_records(ctx, agent):
    """{session id: {app_id, title, archived, parent, active}} from the agent's desktop app records (current.yaml
    `apps`), read-only; {} when the app keeps none here. A record it cannot read is skipped."""
    import glob
    spec = ((load_yaml((Path(__file__).with_name("current.yaml")).read_text(encoding="utf-8")) or {})
            .get("apps") or {}).get(agent) or {}
    system = "win32" if ctx.platform.startswith("win") else "darwin" if ctx.platform == "darwin" else "linux"
    fill = {"home": str(ctx.home), "appdata": str(ctx.app_data()),
            "localappdata": ctx.env.get("LOCALAPPDATA") or str(ctx.home / "AppData" / "Local")}
    fields, found = spec.get("fields") or {}, {}
    for pattern in spec.get(system) or []:
        for name in glob.glob(pattern.format(**fill)):
            data = load_json(Path(name))
            if not isinstance(data, dict) or not data.get(fields.get("session", "")):
                continue
            parent = "" if _dig(data, fields.get("detached", "")) else str(_dig(data, fields.get("parent", "")) or "")
            found.setdefault(str(data[fields["session"]]), {
                "app_id": str(_dig(data, fields.get("app_id", "")) or ""), "title": str(_dig(data, fields.get("title", "")) or ""),
                "archived": bool(_dig(data, fields.get("archived", ""))), "parent": parent,
                "active": iso(_dig(data, fields.get("active", ""))), "model": str(_dig(data, fields.get("model", "")) or "")})
    return found


def _title_from(text):
    text = " ".join((text or "").split())
    return text[:80]


# --------------------------------------------------------------------------------------------- Claude Code

class ClaudeCode(Adapter):
    agent = "claude"
    label = "Claude Code (JSONL under ~/.claude/projects)"

    def root(self, ctx):
        return Path(ctx.env.get("CLAUDE_CONFIG_DIR") or ctx.home / ".claude") / "projects"

    def stores(self, ctx):
        return [("projects", self.root(ctx))]

    def discover(self, ctx):
        root = self.root(ctx)
        if not root.is_dir():
            return
        apps = app_records(ctx, self.agent)
        for path in sorted(root.glob("*/*.jsonl")):
            title = summary = project = model = ""
            for row in jsonl(path, HEAD):
                if not isinstance(row, dict):
                    continue
                project = project or str(row.get("cwd") or "")
                if row.get("type") == "assistant" and isinstance(row.get("message"), dict):
                    model = str(row["message"].get("model") or model)
                if row.get("type") == "summary" and row.get("summary"):
                    summary = str(row["summary"])
                elif row.get("type") == "ai-title" and row.get("aiTitle"):
                    summary = str(row["aiTitle"])
                elif not title and row.get("type") == "user" and not row.get("isMeta"):
                    title = _title_from(next((m.text for m in self._row(row) if m.kind == "text" and m.role == "user"), ""))
                if project and (summary or title) and model:
                    break
            app = apps.get(path.stem, {})
            yield Session(self.agent, path.stem, app.get("title") or summary or title, project or path.parent.name,
                          app.get("active") or mtime_iso(path), str(path), ref={"path": str(path)},
                          app_id=app.get("app_id", ""), parent=app.get("parent", ""), archived=app.get("archived"),
                          model=app.get("model") or (model if model != "<synthetic>" else ""))

    def _row(self, row):
        message = row.get("message")
        if row.get("type") not in ("user", "assistant") or not isinstance(message, dict):
            return
        ts = iso(row.get("timestamp"))
        for item in block_messages(message.get("role") or row["type"], message.get("content"), ts):
            if item.kind == "tool_result":
                item.role = "tool"
            yield item

    def messages(self, ctx, session):
        for row in jsonl(ctx.snap.get(session.ref["path"])):
            if isinstance(row, dict) and not row.get("isMeta"):
                yield from self._row(row)


# ------------------------------------------------------------------------------------------------- Codex

class Codex(Adapter):
    agent = "codex"
    label = "OpenAI Codex (rollout JSONL under ~/.codex)"

    def base(self, ctx):
        return Path(ctx.env.get("CODEX_HOME") or ctx.home / ".codex")

    def stores(self, ctx):
        return [("sessions", self.base(ctx) / "sessions"), ("archived", self.base(ctx) / "archived_sessions"),
                ("titles", self.base(ctx) / "session_index.jsonl")]

    def discover(self, ctx):
        base = self.base(ctx)
        titles = {}
        index = base / "session_index.jsonl"
        if index.is_file():
            for row in jsonl(index):
                if isinstance(row, dict) and isinstance(row.get("thread_name"), str):
                    titles[row.get("id")] = row["thread_name"]
        for folder in ("sessions", "archived_sessions"):
            for path in sorted((base / folder).rglob("rollout-*.jsonl")):
                sid = codex_id(path)
                if not sid:
                    continue
                project = provider = model = ""
                for row in jsonl(path, HEAD):
                    payload = row.get("payload") if isinstance(row, dict) else None
                    if not isinstance(payload, dict):
                        continue
                    if row.get("type") == "session_meta":
                        project = str(payload.get("cwd") or "")
                        provider = str(payload.get("model_provider") or "")
                    model = str(payload.get("model") or model)
                yield Session(self.agent, sid, titles.get(sid, ""), project, mtime_iso(path), str(path),
                              ref={"path": str(path)}, model=model, provider=provider)

    def messages(self, ctx, session):
        old = review.Session("codex", session.sid, ctx.snap.get(session.ref["path"]))
        for role, ts, body in review.messages(old):
            if role in ("user", "assistant"):
                yield Message(role, body, "text", iso(ts))
            else:
                kind = "tool_call" if role.endswith("call") else "tool_result" if role.endswith("output") else "other"
                yield Message("tool", body, kind, iso(ts))


# ------------------------------------------------------------------------------ Antigravity IDE and agy

class _Gemini(Adapter):
    """Antigravity IDE and the agy CLI keep a JSONL transcript per brain folder (and native .db/.pb conversations
    that only the app can read: listed as such). One class per name, one shared reader."""
    source = ""

    def stores(self, ctx):
        folders = ("antigravity", "antigravity-ide") if self.source == "antigravity" else ("antigravity-cli",)
        return [(f, ctx.home / ".gemini" / f) for f in folders]

    def discover(self, ctx):
        for old in review.antigravity(ctx.home):
            if old.source != self.source:
                continue
            title = old.title
            if not title and old.available:
                for row in jsonl(old.path, HEAD):
                    if isinstance(row, dict) and row.get("type") == "USER_INPUT":
                        title = _title_from(text_of(first(row, "content", "text", "message", default="")))
                        break
            yield Session(self.agent, old.sid, title, old.project, mtime_iso(old.path), str(old.path),
                          readable=old.available, ref={"path": str(old.path)})

    def messages(self, ctx, session):
        if not session.readable:
            raise ValueError("native conversation found, but no readable transcript is present")
        old = review.Session(self.source, session.sid, ctx.snap.get(session.ref["path"]))
        for role, ts, body in review.messages(old):
            if role == "USER_INPUT":
                yield Message("user", body, "text", iso(ts))
            elif role == "PLANNER_RESPONSE":
                yield Message("assistant", body, "text", iso(ts))
            else:
                yield Message("tool", f"{role}\n{body}", "other", iso(ts))


class Antigravity(_Gemini):
    agent = source = "antigravity"
    label = "Antigravity IDE (transcripts under ~/.gemini/antigravity)"


class Agy(_Gemini):
    agent = source = "agy"
    label = "agy, the Antigravity CLI (transcripts under ~/.gemini/antigravity-cli)"


# ------------------------------------------------------------------------------------- Gorilla OpenCode

class GorillaOpenCode(Adapter):
    agent = "gorilla-opencode"
    label = "Gorilla OpenCode (SQLite gorilla-opencode.db)"

    def db(self, ctx):
        if ctx.database:
            return Path(ctx.database)
        from fieldkit.tokens.session_cost import _opencode_data
        return _opencode_data(ctx.home) / "gorilla-opencode.db"

    def stores(self, ctx):
        return [("database", self.db(ctx))]

    def discover(self, ctx):
        db = self.db(ctx)
        if not db.is_file():
            return
        columns = {row[1] for row in sqlite_rows(ctx, db, "PRAGMA table_info(sessions)")}
        if not columns:
            return
        project = "started_in" if "started_in" in columns else "NULL"
        changed = "updated_at" if "updated_at" in columns else "NULL"
        parent = "parent_session_id" if "parent_session_id" in columns else "NULL"
        models = dict(sqlite_rows(ctx, db, "SELECT session_id, model FROM messages m WHERE model IS NOT NULL AND "
                                           "model != '' AND created_at = (SELECT MAX(created_at) FROM messages n WHERE "
                                           "n.session_id = m.session_id AND model IS NOT NULL AND model != '')"))
        for sid, title, cwd, updated, up in sqlite_rows(
                ctx, db, f"SELECT id,title,{project},{changed},{parent} FROM sessions ORDER BY id"):
            yield Session(self.agent, str(sid), title or "", cwd or "", iso(updated), str(db), ref={"db": str(db)},
                          parent=str(up or ""), model=str(models.get(sid) or ""))

    def messages(self, ctx, session):
        rows = sqlite_rows(ctx, Path(session.ref["db"]),
                           "SELECT role,created_at,parts FROM messages WHERE session_id=? ORDER BY created_at,rowid",
                           (session.sid,))
        for role, ts, parts in rows:
            try:
                parts = json.loads(parts)
            except (TypeError, ValueError):
                continue
            for part in review.redact(parts):
                kind = part.get("type")
                data = part.get("data")
                if kind == "text":
                    if isinstance(data, dict):
                        data = data.get("text", data.get("Text", data))
                    yield Message(role if role in ("user", "assistant") else "tool", text_of(data), "text", iso(ts))
                else:
                    yield Message("tool", f"{kind}\n{pretty(data)}",
                                  "tool_call" if "call" in str(kind) else "tool_result" if "result" in str(kind) else "other",
                                  iso(ts))


# ----------------------------------------------------------------------------------------- ChatGPT export

class ChatGPT(Adapter):
    agent = "chatgpt"
    label = "ChatGPT data export (ZIP or conversations.json you downloaded)"

    def path(self, ctx):
        value = ctx.chatgpt or ctx.env.get("FIELDKIT_CHATGPT_EXPORT")
        return Path(value) if value else None

    def stores(self, ctx):
        path = self.path(ctx)
        return [("export", path)] if path else []

    def discover(self, ctx):
        path = self.path(ctx)
        if path is None or not path.is_file():
            return
        for old in review.chat_sessions(path):
            yield Session(self.agent, old.sid, old.title, old.project, iso(old.activity), str(path),
                          ref={"path": str(path)})

    def messages(self, ctx, session):
        for old in review.chat_sessions(Path(session.ref["path"])):
            if old.sid == session.sid:
                for role, ts, body in review.messages(old):
                    yield Message(role if role in ("user", "assistant") else "tool", body, "text" if role in (
                        "user", "assistant") else "other", iso(ts))
                return


# --------------------------------------------------------------------------------------- Kiro and Bob

def workspace_name(folder):
    """Kiro names a workspace folder by the base64 of its path (standard, URL-safe, padded or not)."""
    padded = folder + "=" * (-len(folder) % 4)
    for variant in (base64.b64decode, base64.urlsafe_b64decode):
        for candidate in (folder, padded, folder.replace("_", "="), padded.replace("_", "=")):
            try:
                decoded = variant(candidate).decode("utf-8")
            except (binascii.Error, UnicodeDecodeError, ValueError):
                continue
            if decoded.strip() and decoded.isprintable():
                return decoded
    return folder


def file_history(path):
    """The history entries of a JSON or JSONL session file, whatever key holds them."""
    if path.suffix == ".jsonl":
        return [row for row in jsonl(path) if isinstance(row, dict)]
    data = load_json(path)
    if isinstance(data, list):
        return data
    return first(data, "history", "messages", "entries", "conversation", default=[]) if isinstance(data, dict) else []


class Kiro(Adapter):
    agent = "kiro"
    label = "Kiro IDE and CLI (workspace-sessions JSON, state.vscdb, ~/.kiro)"

    def agent_root(self, ctx):
        return ctx.app_data() / "Kiro" / "User" / "globalStorage" / "kiro.kiroagent"

    def stores(self, ctx):
        user = ctx.app_data() / "Kiro" / "User"
        return [("workspace-sessions", self.agent_root(ctx) / "workspace-sessions"),
                ("global-state", user / "globalStorage" / "state.vscdb"),
                ("workspace-state", user / "workspaceStorage"), ("cli", self.cli_root(ctx))]

    def discover(self, ctx):
        root = self.agent_root(ctx)
        sessions = root / "workspace-sessions"
        if sessions.is_dir():
            for folder in sorted(p for p in sessions.iterdir() if p.is_dir()):
                workspace = workspace_name(folder.name)
                meta = {}
                data = load_json(folder / "sessions.json")
                for entry in data if isinstance(data, list) else [data] if isinstance(data, dict) else []:
                    if isinstance(entry, dict) and (sid := first(entry, "sessionId", "id", "session_id")):
                        meta[str(sid)] = entry
                for path in sorted(folder.glob("*.json")):
                    if path.name != "sessions.json":
                        entry = meta.get(path.stem, {})
                        yield Session(self.agent, path.stem, str(first(entry, "title", "name", default="")), workspace,
                                      iso(first(entry, "dateCreated", "createdAt", "timestamp")) or mtime_iso(path),
                                      str(path), ref={"kind": "file", "path": str(path)})
        for pattern in ("*/sessions/*.json", "*/chats/*.json"):
            for path in sorted(root.glob(pattern)) if root.is_dir() else []:
                yield Session(self.agent, path.stem, "", path.parent.parent.name, mtime_iso(path), str(path),
                              ref={"kind": "file", "path": str(path)})
        cli = self.cli_root(ctx)
        for meta in sorted(cli.glob("*/sess_*/session.json")):      # Kiro CLI v3: one folder per session
            data = load_json(meta) or {}
            log = meta.with_name("messages.jsonl")
            paths = data.get("workspacePaths") or data.get("rootPaths") or [""]
            yield Session(self.agent, str(data.get("id") or meta.parent.name), str(data.get("title") or ""),
                          str(paths[0]) if paths else "", iso(data.get("lastModifiedAt") or data.get("createdAt")) or mtime_iso(meta),
                          str(meta.parent), readable=log.is_file(), ref={"kind": "kiro3", "log": str(log)})
        for path in sorted(p for pattern in ("*.json", "*.jsonl") for p in cli.glob(pattern)):
            yield Session(self.agent, path.stem, "", "", mtime_iso(path), str(path), ref={"kind": "file", "path": str(path)})
        user = ctx.app_data() / "Kiro" / "User"
        for db in [user / "globalStorage" / "state.vscdb", *sorted((user / "workspaceStorage").glob("*/state.vscdb"))]:
            if db.is_file():
                yield from vscdb_sessions(ctx, db, self.agent)

    def cli_root(self, ctx):
        return Path(ctx.env.get("KIRO_HOME") or ctx.home / ".kiro") / "sessions"

    def _cli_rows(self, ctx, session):
        """Kiro CLI v3 messages.jsonl: {id, timestamp, payload: {type: user | assistant | tool_call | tool_result |
        agent_note | sub_agent_*, ...}}; bookkeeping payloads (turn_start, usage_summary, ...) are not messages."""
        for row in jsonl(ctx.snap.get(session.ref["log"])):
            payload = row.get("payload") if isinstance(row, dict) else None
            if not isinstance(payload, dict):
                continue
            kind, ts = payload.get("type"), iso(row.get("timestamp"))
            if kind in ("user", "assistant"):
                yield Message(kind, str(payload.get("content") or ""), "text", ts)
            elif kind == "tool_call":
                yield Message("tool", f"{payload.get('toolName', 'tool')} {pretty(payload.get('args', {}))}", "tool_call", ts)
            elif kind == "tool_result":
                yield Message("tool", str(payload.get("content") or ""), "tool_result", ts)
            elif kind == "agent_note":
                yield Message("assistant", str(payload.get("content") or ""), "other", ts)
            elif kind == "sub_agent_start":
                yield Message("tool", f"sub-agent {payload.get('subAgentName', '')}: {payload.get('prompt', '')}", "tool_call", ts)
            elif kind == "sub_agent_complete":
                yield Message("tool", str(payload.get("response") or payload.get("errorMessage") or ""), "tool_result", ts)

    def messages(self, ctx, session):
        if session.ref.get("kind") == "kiro3":
            if not session.readable:
                raise ValueError("session folder found, but it holds no messages.jsonl")
            yield from self._cli_rows(ctx, session)
        elif session.ref.get("kind") == "vscdb":
            yield from vscdb_messages(ctx, session.ref)
        else:
            yield from history_messages(file_history(Path(ctx.snap.get(session.ref["path"]))))


BOB_APP_NAMES = ("IBM Bob", "Bob-IDE", "ibm-bob", "Bob")


class IbmBob(Adapter):
    agent = "bob"
    label = "IBM Bob (bob.db, task folders, exported bob-tasks-*.json, state.vscdb)"

    def db(self, ctx):
        return ctx.home / ".bob" / "db" / "bob.db"

    def task_roots(self, ctx):
        roots = [ctx.app_data() / name / "User" / "globalStorage" / "ibm.bob-code" / "tasks" for name in BOB_APP_NAMES]
        roots += [ctx.home / ".config" / name / "User" / "globalStorage" / "ibm.bob-code" / "tasks" for name in BOB_APP_NAMES]
        roots += [ctx.home / "snap" / "ibm-bob" / "current" / ".config" / "IBM Bob" / "User" / "globalStorage" / "ibm.bob-code" / "tasks",
                  ctx.home / ".var" / "app" / "com.ibm.Bob" / "config" / "IBM Bob" / "User" / "globalStorage" / "ibm.bob-code" / "tasks"]
        return list(dict.fromkeys(roots))

    def stores(self, ctx):
        return [("database", self.db(ctx)), *(("tasks", r) for r in self.task_roots(ctx)),
                *(("exports", d) for d in ctx.dirs)]

    def discover(self, ctx):
        db = self.db(ctx)
        if db.is_file():
            try:
                tasks = self._rows(ctx, db, "SELECT * FROM tasks ORDER BY created_at")
            except (ValueError, IndexError):
                tasks = []
            for task in tasks:
                yield Session(self.agent, str(task.get("id")), str(first(task, "title", "first_message", default="")),
                              str(task.get("directory") or ""), iso(first(task, "updated_at", "created_at")), str(db),
                              ref={"kind": "db", "db": str(db)})
        for root in self.task_roots(ctx):
            if root.is_dir():
                for folder in sorted(p for p in root.iterdir() if p.is_dir()):
                    api, ui = folder / "api_conversation_history.json", folder / "ui_messages.json"
                    if api.is_file() or ui.is_file():
                        meta = load_json(folder / "task_metadata.json") or {}
                        yield Session(self.agent, folder.name, str(first(meta, "title", "task", "name", default="")), "",
                                      iso(first(meta, "createdAt", "created_at", "timestamp")) or mtime_iso(folder),
                                      str(folder), ref={"kind": "store", "api": str(api), "ui": str(ui)})
        for folder in ctx.dirs:
            for path in sorted(Path(folder).glob("bob-tasks-*.json")):
                data = load_json(path)
                for entry in (data or {}).get("tasks", []) if isinstance(data, dict) else []:
                    task = entry.get("task", {}) if isinstance(entry, dict) else {}
                    yield Session(self.agent, str(task.get("id")), str(first(task, "title", "first_message", default="")),
                                  str((data or {}).get("workspace") or ""), iso(first(task, "updated_at", "created_at")),
                                  str(path), ref={"kind": "files", "path": str(path)})
        for name in BOB_APP_NAMES:
            vsc = ctx.app_data() / name / "User" / "globalStorage" / "state.vscdb"
            if vsc.is_file():
                yield from vscdb_sessions(ctx, vsc, self.agent)

    def _rows(self, ctx, db, query, params=()):
        import sqlite3
        from contextlib import closing
        try:
            with closing(sqlite3.connect(ctx.snap.get(db))) as con:
                cursor = con.execute(query, params)
                names = [c[0] for c in cursor.description]
                return [dict(zip(names, row)) for row in cursor.fetchall()]
        except (sqlite3.Error, OSError):
            return []

    def messages(self, ctx, session):
        kind = session.ref.get("kind")
        if kind == "vscdb":
            yield from vscdb_messages(ctx, session.ref)
        elif kind == "db":
            for row in self._rows(ctx, Path(session.ref["db"]),
                                  "SELECT role, data, created_at FROM messages WHERE task_id=? ORDER BY created_at, id",
                                  (session.sid,)):
                yield from self._row(row["role"], _json(row["data"]), iso(row["created_at"]))
        elif kind == "files":
            data = load_json(ctx.snap.get(session.ref["path"])) or {}
            for entry in data.get("tasks", []):
                if str((entry.get("task") or {}).get("id")) == session.sid:
                    for message in entry.get("messages", []):
                        yield from self._row(message.get("role", "unknown"), message.get("data", {}),
                                             iso(message.get("createdAt")))
        else:
            for key in ("api", "ui"):
                path = Path(session.ref.get(key, ""))
                if path.is_file():
                    data = load_json(ctx.snap.get(path))
                    history = data if isinstance(data, list) else first(data, "messages", "history", default=[])
                    yield from history_messages(history)
                    return

    def _row(self, role, data, ts):
        """One bob.db message row, as bob.db keeps it: content, reasoning, toolCalls, toolUsage, nested messages."""
        if not isinstance(data, dict):
            yield Message(str(role), pretty(data), "other", ts)
            return
        if role == "tool":
            usage = data.get("toolUsage") if isinstance(data.get("toolUsage"), dict) else {}
            signature = usage.get("signature") if isinstance(usage.get("signature"), dict) else {}
            yield Message("tool", f"{signature.get('name', 'tool')} {pretty(signature.get('arguments', {}))}", "tool_call", ts)
            yield Message("tool", text_of(data.get("content", "")), "tool_result", ts)
            for nested in data.get("messages") or []:
                if isinstance(nested, dict):
                    body = nested if "content" in nested else nested.get("data", {})
                    yield from self._row(str(nested.get("role", "unknown")), body, ts)
            return
        reasoning = first(data, "reasoning", "thinking")
        if reasoning:
            yield Message(str(role), text_of(reasoning), "thinking", ts)
        yield from block_messages(str(role), data.get("content"), ts)
        calls = data.get("toolCalls") or []
        for call in calls if isinstance(calls, list) else [calls]:
            if isinstance(call, dict):
                name = first(call, "name", "toolName", "tool_name", default="tool")
                yield Message("tool", f"{name} {pretty(first(call, 'arguments', 'input', 'parameters', 'args', default={}))}",
                              "tool_call", ts)
            else:
                yield Message("tool", pretty(call), "tool_call", ts)


def _json(value):
    if isinstance(value, (dict, list)) or value is None:
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


# Equal footing: this order is alphabetical, not a preference. A test fails when an agent is missing or has no fixture.
ADAPTERS = {a.agent: a for a in (Agy(), Antigravity(), ChatGPT(), ClaudeCode(), Codex(), GorillaOpenCode(), IbmBob(),
                                 Kiro())}
