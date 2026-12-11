"""Shared parts of the session reader: the one record every agent's adapter returns, the read-only copy of a store,
the Markdown renderer and the readers for the JSON shapes (Anthropic-style blocks, VS Code state.vscdb) that several
agents share. No agent is the default: nothing in here knows one agent better than another."""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fieldkit.capture.store import redact, redact_text

KINDS = ("text", "thinking", "tool_call", "tool_result", "other")


@dataclass
class Session:
    agent: str
    sid: str
    title: str = ""
    project: str = ""
    updated: str = ""          # ISO 8601 UTC, "" when the store keeps no time
    store: str = ""            # the file or database it was found in (shown, never written to)
    readable: bool = True      # False: only a native binary store exists (listed, cannot be read)
    ref: dict = field(default_factory=dict)   # what the adapter needs to read it again
    app_id: str = ""           # the id the agent's app shows (Claude desktop local_...), "" when it is the same
    parent: str = ""           # the app or session id of the session that started this one, "" when none
    archived: bool | None = None   # None: the agent keeps no open/archived state
    model: str = ""            # the model the session last used, "" when the store does not say
    provider: str = ""         # the AI provider, as the agent records it; else derived from the model (current.yaml)

    def row(self):
        return {"agent": self.agent, "id": self.sid, "title": " ".join(redact_text(self.title or "").split()),
                "project": self.project, "updated": self.updated, "store": self.store,
                "readable": self.readable, "app_id": self.app_id, "parent": self.parent, "archived": self.archived,
                "model": self.model, "provider": self.provider}


@dataclass
class Message:
    role: str
    text: str
    kind: str = "text"         # one of KINDS: dialogue is kind "text" of the roles user and assistant
    ts: str = ""


def iso(value):
    """Any time a store keeps (ISO text, epoch seconds, epoch milliseconds) as ISO 8601 UTC; "" when unreadable."""
    if value in (None, ""):
        return ""
    try:
        if isinstance(value, str) and not re.fullmatch(r"\d+(\.\d+)?", value.strip()):
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(
                timezone.utc).isoformat()
        number = float(value)
        if number > 1e11:      # milliseconds
            number /= 1000
        return datetime.fromtimestamp(number, timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return ""


def mtime_iso(path):
    try:
        return datetime.fromtimestamp(Path(path).stat().st_mtime, timezone.utc).isoformat()
    except OSError:
        return ""


class Snapshots:
    """Read-only access: every store is copied (a database with its -wal and -shm) into a private temporary folder
    before it is opened, so a running app's file is never locked, never written and never changed. One copy per file
    per run; `close()` removes the folder."""

    def __init__(self):
        self._dir = None
        self._copies = {}

    def get(self, path):
        path = Path(path)
        key = str(path)
        if key not in self._copies:
            if self._dir is None:
                self._dir = Path(tempfile.mkdtemp(prefix="fk-agent-sessions-"))
            target = self._dir / f"{len(self._copies)}-{path.name}"
            shutil.copyfile(path, target)
            for suffix in ("-wal", "-shm"):
                side = path.with_name(path.name + suffix)
                if side.is_file():
                    try:
                        shutil.copyfile(side, target.with_name(target.name + suffix))
                    except OSError:
                        pass   # a side file a running app holds: the main file still reads
            self._copies[key] = target
        return self._copies[key]

    def close(self):
        if self._dir is not None:
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir = None
            self._copies = {}


@dataclass
class Ctx:
    """Where to look. Tests and `--home` point it at a synthetic home; by default it is this computer."""
    home: Path = field(default_factory=lambda: Path.home())
    platform: str = field(default_factory=lambda: sys.platform)
    env: dict = field(default_factory=lambda: dict(os.environ))
    snap: Snapshots = field(default_factory=Snapshots)
    chatgpt: Path | None = None        # a downloaded ChatGPT export (ZIP or conversations JSON)
    database: Path | None = None       # a custom Gorilla OpenCode database
    dirs: list = field(default_factory=list)   # extra folders holding exported files (bob-tasks-*.json)

    def app_data(self):
        """The folder where VS Code style apps keep their User/ folder, per system."""
        if self.platform.startswith("win"):
            return Path(self.env.get("APPDATA") or self.home / "AppData" / "Roaming")
        if self.platform == "darwin":
            return self.home / "Library" / "Application Support"
        return Path(self.env.get("XDG_CONFIG_HOME") or self.home / ".config")


def sqlite_rows(ctx, path, query, params=()):
    """Rows of a query against a private copy of a SQLite store; [] when it is not a readable database."""
    try:
        with closing(sqlite3.connect(ctx.snap.get(path))) as con:
            return con.execute(query, params).fetchall()
    except (sqlite3.Error, OSError):
        return []


def jsonl(path, limit=None):
    """Objects of a JSONL file; a line that is not JSON is skipped, a half-written last line included."""
    with open(path, "rb") as stream:
        data = stream.read() if limit is None else stream.read(limit)
    for line in data.splitlines():
        line = line.strip()
        if line:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def load_json(path):
    try:
        with open(path, encoding="utf-8-sig") as stream:
            return json.load(stream)
    except (OSError, ValueError):
        return None


def pretty(value):
    try:
        return json.dumps(value, indent=2, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def first(data, *keys, default=None):
    for key in keys:
        if isinstance(data, dict) and data.get(key) is not None:
            return data[key]
    return default


def text_of(value):
    """The text of a content value of any shape."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n\n".join(t for t in (text_of(v) for v in value) if t)
    if isinstance(value, dict) and isinstance(value.get("text"), str):
        return value["text"]
    return pretty(value)


def block_messages(role, content, ts=""):
    """Anthropic-style content (a string, one block or a list of blocks: text, thinking, tool_use, tool_result,
    image, plus Roo/Cline style say/ask) as messages. A shape nobody knows is kept as raw JSON, never dropped."""
    if content is None:
        return
    if isinstance(content, str):
        if content:
            yield Message(role, content, "text", ts)
        return
    if isinstance(content, dict):
        content = [content]
    if not isinstance(content, list):
        yield Message(role, pretty(content), "other", ts)
        return
    for block in content:
        if isinstance(block, str):
            yield Message(role, block, "text", ts)
            continue
        if not isinstance(block, dict):
            yield Message(role, pretty(block), "other", ts)
            continue
        kind = block.get("type", "")
        if kind in ("text", "input_text", "output_text"):
            yield Message(role, block.get("text", ""), "text", ts)
        elif kind in ("thinking", "reasoning"):
            yield Message(role, str(first(block, "thinking", "reasoning", "text", default="")), "thinking", ts)
        elif kind == "image":
            source = block.get("source")
            yield Message(role, f"[image: {source.get('media_type', 'unknown') if isinstance(source, dict) else 'unknown'}]",
                          "other", ts)
        elif kind == "tool_use":
            yield Message("tool", f"{block.get('name', 'tool')} {pretty(first(block, 'input', 'arguments', 'parameters', default={}))}",
                          "tool_call", ts)
        elif kind == "tool_result":
            yield Message("tool", text_of(block.get("content", "")), "tool_result", ts)
        elif kind in ("say", "ask"):
            yield Message("assistant" if kind == "say" else "user", text_of(first(block, "text", "content", default="")),
                          "text", ts)
        else:
            yield Message(role, pretty(block), "other", ts)


def entry_pairs(entry):
    """(role, content) pairs of a history entry in any of the shapes Kiro and Bob wrote: {message}, {role, content},
    {request, response}; an unknown entry is role "unknown" with the entry itself."""
    if not isinstance(entry, dict):
        return [("unknown", entry)]
    if isinstance(entry.get("message"), dict):
        return [(entry["message"].get("role", "unknown"), entry["message"].get("content", ""))]
    if "role" in entry:
        return [(entry.get("role", "unknown"), entry.get("content", ""))]
    if entry.get("type") in ("say", "ask"):
        return [("assistant" if entry["type"] == "say" else "user", entry)]
    pairs = []
    for side, role in (("request", "user"), ("response", "assistant")):
        if entry.get(side) is not None:
            part = entry[side]
            pairs.append((role, part.get("content", part) if isinstance(part, dict) else part))
    return pairs or [("unknown", entry)]


def history_messages(history):
    for entry in history if isinstance(history, list) else []:
        for role, content in entry_pairs(entry):
            yield from block_messages(str(role), content)


CHATLIKE = re.compile(r"chat|session|conversation|history|task|thread", re.I)


def vscdb_sessions(ctx, db, agent, workspace=""):
    """Sessions in a VS Code style state.vscdb (SQLite table ItemTable: key, value). The key names that look like
    chat storage are read and any JSON array of role/content messages, or an object holding such arrays, is a
    session. What is not recognized is skipped, not guessed."""
    rows = sqlite_rows(ctx, db, "SELECT key, value FROM ItemTable")
    for key, value in rows:
        if not isinstance(key, str) or not CHATLIKE.search(key):
            continue
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace")
        try:
            data = json.loads(value)
        except (TypeError, ValueError):
            continue
        for sid, title, history in _vscdb_histories(key, data):
            yield Session(agent, sid, title, workspace, mtime_iso(db), str(db),
                          ref={"kind": "vscdb", "db": str(db), "key": key, "sid": sid})


def _vscdb_histories(key, data):
    def is_history(items):
        return isinstance(items, list) and items and all(
            isinstance(i, dict) and ("role" in i or "message" in i or "request" in i) for i in items)

    if is_history(data):
        yield key, key, data
    elif isinstance(data, dict):
        for name in ("history", "messages", "entries"):
            if is_history(data.get(name)):
                yield str(first(data, "sessionId", "id", default=key)), str(first(data, "title", "name", default="")), data[name]
                return
        for name, value in data.items():
            if isinstance(value, dict):
                for sid, title, history in _vscdb_histories(f"{key}/{name}", value):
                    yield sid, title, history
            elif is_history(value):
                yield f"{key}/{name}", name, value
    elif isinstance(data, list):
        for index, item in enumerate(data):
            if isinstance(item, dict):
                for sid, title, history in _vscdb_histories(f"{key}[{index}]", item):
                    yield sid, title, history


def vscdb_messages(ctx, ref):
    rows = sqlite_rows(ctx, Path(ref["db"]), "SELECT value FROM ItemTable WHERE key=?", (ref["key"],))
    for (value,) in rows:
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace")
        try:
            data = json.loads(value)
        except (TypeError, ValueError):
            return
        for sid, _title, history in _vscdb_histories(ref["key"], data):
            if sid == ref["sid"]:
                yield from history_messages(history)
                return


def render(session, messages, depth="dialogue"):
    """A private Markdown copy. depth "dialogue": what the user and the assistant said; "full": also thinking and
    tool calls and results. Everything is indented as literal text (a transcript can hold active HTML or remote
    images) and passed through the secret redactor."""
    lines = [f"# {redact_text(session.title) or session.agent}", "",
             f"Session: {session.agent} / {session.sid}", ""]
    count = 0
    for message in messages:
        if depth == "dialogue" and not (message.kind == "text" and message.role in ("user", "assistant")):
            continue
        literal = "\n".join("    " + line for line in redact_text(message.text).splitlines())
        lines.extend([f"## {message.role} [{message.kind}] {message.ts}".replace(" [text]", "").rstrip(), "", literal, ""])
        count += 1
    if not count:
        raise ValueError("no readable messages in the selected session")
    return "\n".join(lines)


def safe(text, limit=60):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text or "")[:limit] or "x"


__all__ = ["Session", "Message", "Ctx", "Snapshots", "iso", "mtime_iso", "sqlite_rows", "jsonl", "load_json",
           "pretty", "first", "text_of", "block_messages", "entry_pairs", "history_messages", "vscdb_sessions",
           "vscdb_messages", "render", "safe", "redact", "KINDS"]
