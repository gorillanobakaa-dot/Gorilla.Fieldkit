"""Find local session records and render a private, point-in-time Markdown copy."""
import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import zipfile

from .capture.store import redact, redact_text
from .capture.session_history import codex_id

SOURCES = ("antigravity", "agy", "codex", "gorilla-opencode", "chatgpt")
CHAT_FILE = re.compile(r"conversations(?:[-_]\d+)?\.json$")


@dataclass
class Session:
    source: str
    sid: str
    path: Path
    title: str = ""
    chat: dict | None = None
    available: bool = True


def connect(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def antigravity(home):
    stores = [(name, home / ".gemini" / folder) for name, folder in (
        ("antigravity", "antigravity"), ("antigravity", "antigravity-ide"), ("agy", "antigravity-cli"))]
    transcripts = {}
    inventory = {}
    for source, root in stores:
        for brain in (root / "brain").glob("*"):
            logs = brain / ".system_generated" / "logs"
            for rank, path in enumerate((logs / "transcript_full.jsonl", logs / "transcript.jsonl",
                                         brain / "transcript_full.jsonl", brain / "transcript.jsonl")):
                if path.is_file() and path.stat().st_size:
                    key = source, brain.name
                    if key not in transcripts or rank < transcripts[key][0]:
                        transcripts[key] = rank, path
                    break
        for file in sorted((root / "conversations").glob("*")):
            if file.suffix in (".db", ".pb"):
                inventory.setdefault((source, file.stem), file)
    for source, sid in sorted(inventory.keys() | transcripts.keys()):
        match = transcripts.get((source, sid))
        if not match:
            match = next((value for (_, other), value in transcripts.items() if other == sid), None)
        yield Session(source, sid, match[1] if match else inventory[source, sid], available=bool(match))


def chat_sessions(path):
    def records(data):
        if not isinstance(data, list):
            raise ValueError("expected an array of exported conversations")
        for row in data:
            sid = row.get("conversation_id") or row.get("id")
            if not sid or not isinstance(row.get("mapping"), dict):
                raise ValueError("unrecognized ChatGPT conversation")
            yield Session("chatgpt", sid, path, row.get("title") or "", chat=row)

    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = sorted(n for n in archive.namelist() if CHAT_FILE.fullmatch(Path(n).name))
            if not names:
                raise ValueError("ZIP contains no conversations JSON")
            for name in names:
                with archive.open(name) as stream:
                    yield from records(json.load(stream))
    else:
        with path.open(encoding="utf-8-sig") as stream:
            yield from records(json.load(stream))


def discover(args):
    home = Path.home()
    if args.source in (None, "antigravity", "agy"):
        yield from (s for s in antigravity(home) if not args.source or args.source == s.source)
    if args.source in (None, "codex"):
        base = Path(os.getenv("CODEX_HOME") or home / ".codex")
        from .handoff import codex_titles
        titles = codex_titles(base)
        for folder in ("sessions", "archived_sessions"):
            for path in (base / folder).rglob("rollout-*.jsonl"):
                sid = codex_id(path)
                if sid:
                    yield Session("codex", sid, path, titles.get(sid, ""))
    if args.source in (None, "gorilla-opencode"):
        from .tokens.session_cost import _opencode_data
        db = args.database or _opencode_data() / "gorilla-opencode.db"
        if db.is_file() or args.database:
            with connect(db) as con:
                for sid, title in con.execute("SELECT id,title FROM sessions ORDER BY id"):
                    yield Session("gorilla-opencode", sid, db, title or "")
    if args.source in (None, "chatgpt") and args.chatgpt:
        yield from chat_sessions(args.chatgpt)


def display(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n\n".join(display(item) for item in value)
    if isinstance(value, dict) and isinstance(value.get("text"), str):
        return value["text"]
    return json.dumps(value, ensure_ascii=False, indent=2)


def messages(session):
    if not session.available:
        raise ValueError("native conversation found, but no readable Antigravity transcript is present")
    if session.chat is not None:
        mapping = session.chat["mapping"]
        children = {}
        roots = []
        for node_id, node in mapping.items():
            parent = node.get("parent")
            if parent in mapping:
                children.setdefault(parent, []).append(node_id)
            else:
                roots.append(node_id)
        pending = list(reversed(roots))
        seen = set()
        while pending:
            node_id = pending.pop()
            seen.add(node_id)
            node = mapping[node_id]
            pending.extend(reversed(children.get(node_id, [])))
            msg = node.get("message")
            if msg:
                content = msg.get("content") or {}
                yield (msg["author"]["role"], msg.get("create_time"),
                       display(content.get("parts", content.get("text", content))) +
                       f"\n\n[Node {node_id}, parent {node.get('parent')}]")
        if len(seen) != len(mapping):
            raise ValueError("cyclic ChatGPT conversation mapping")
    elif session.source == "gorilla-opencode":
        with connect(session.path) as con:
            for role, ts, parts in con.execute(
                "SELECT role,created_at,parts FROM messages WHERE session_id=? ORDER BY created_at,rowid",
                (session.sid,),
            ):
                body = []
                for part in redact(json.loads(parts)):
                    data = part.get("data")
                    if isinstance(data, dict) and part.get("type") == "text":
                        data = data.get("text", data.get("Text", data))
                    body.append(display(data) if part.get("type") == "text" else
                                f"{part.get('type')}\n{json.dumps(data, ensure_ascii=False, indent=2)}")
                yield role, ts, "\n\n".join(body)
    else:
        with session.path.open("rb") as stream:
            remaining = os.fstat(stream.fileno()).st_size
            while remaining:
                raw = stream.readline(remaining)
                if not raw:
                    raise ValueError("session changed during export")
                remaining -= len(raw)
                if not raw.strip():
                    continue
                row = json.loads(raw)
                kind = row.get("type", "step")
                if session.source == "codex":
                    if kind != "response_item":
                        continue
                    item = row["payload"]
                    if item.get("type") == "message":
                        yield item["role"], row.get("timestamp"), display(item.get("content", []))
                    elif item.get("type") != "reasoning":
                        yield item.get("type", "item"), row.get("timestamp"), display(redact(item))
                else:
                    fields = ("response", "content", "text", "message", "tool_calls", "tool_result", "output")
                    body = "\n\n".join(display(redact(row[k])) for k in fields if row.get(k))
                    if body:
                        yield kind, row.get("created_at"), body


def render(session):
    lines = [f"# {redact_text(session.title) or session.source}", "", f"Session: {session.source} / {session.sid}", ""]
    count = 0
    for role, timestamp, body in messages(session):
        if isinstance(timestamp, (int, float)):
            timestamp = datetime.fromtimestamp(timestamp, timezone.utc).isoformat()
        # A transcript can contain remote images or active HTML. Render its body as literal text.
        literal = "\n".join("    " + line for line in redact_text(body).splitlines())
        lines.extend([f"## {role} {timestamp or ''}".rstrip(), "", literal, ""])
        count += 1
    if not count:
        raise ValueError("no readable messages in the selected session")
    return "\n".join(lines)


def publish(path, content):
    if path.suffix.lower() != ".md":
        raise ValueError("output must be a new .md file")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
    try:
        temp.write_bytes(content.encode("utf-8"))
        os.link(temp, path)  # Atomically publish only if the destination is still unused.
    finally:
        temp.unlink(missing_ok=True)


def main(argv=None):
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="fieldkit session-review")
    subs = parser.add_subparsers(dest="action", required=True)
    find = subs.add_parser("find", help="list sessions by ID or title")
    find.add_argument("query", nargs="?", default="")
    find.add_argument("--text", action="store_true", help="also search readable message bodies")
    export = subs.add_parser("export", help="write one exact ID to a new Markdown file")
    export.add_argument("id")
    export.add_argument("--out", required=True, type=Path)
    for sub in (find, export):
        sub.add_argument("--source", choices=SOURCES)
        sub.add_argument("--chatgpt", type=Path, help="downloaded ChatGPT export ZIP or conversations JSON")
        sub.add_argument("--database", type=Path, help="custom Gorilla OpenCode database")
    args = parser.parse_args(argv)
    try:
        sessions = sorted(discover(args), key=lambda s: (s.source, s.sid, str(s.path)))
        if args.action == "find":
            for s in sessions:
                query = args.query.casefold()
                matched = query in f"{s.sid} {s.title}".casefold()
                if not matched and args.text and s.available:
                    matched = any(query in body.casefold() for _, _, body in messages(s))
                if matched:
                    status = "transcript" if s.available else "native only"
                    title = " ".join(redact_text(s.title).split())
                    print(f"{s.source}\t{s.sid}\t{status}\t{title}")
            return 0
        matches = [s for s in sessions if s.sid == args.id]
        if len(matches) != 1:
            raise ValueError(f"{len(matches)} matching sessions; use find and select one source and exact ID")
        publish(args.out, render(matches[0]))
        print(f"Exported {args.out}")
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, sqlite3.Error, zipfile.BadZipFile) as exc:
        print(f"session-review: {exc}", file=sys.stderr)
        return 1
