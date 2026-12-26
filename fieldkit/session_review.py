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
from urllib.parse import unquote, urlsplit
import zipfile

from .capture.store import redact, redact_text
from .capture.session_history import codex_id
from .core import heldfile

SOURCES = ("antigravity", "agy", "codex", "gorilla-opencode", "chatgpt")
# Agents only the one reader (fieldkit agent-sessions) knows; session-review find/export hand them over, so the old
# command name keeps working for every agent.
HUB_ONLY = ("claude", "kiro", "bob")
CHAT_FILE = re.compile(r"conversations(?:[-_]\d+)?\.json$")


@dataclass
class Session:
    source: str
    sid: str
    path: Path
    title: str = ""
    chat: dict | None = None
    available: bool = True
    project: str = ""
    activity: object = None
    snapshot_bytes: int | None = None


def connect(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def _pb_strings(data, number):
    """Length-delimited fields `number` of one protobuf message; stops at anything it cannot read."""
    i = 0

    def varint():
        nonlocal i
        value = shift = 0
        while True:
            byte = data[i]
            i += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value

    try:
        while i < len(data):
            tag = varint()
            wire = tag & 7
            if wire == 2:
                size = varint()
                if tag >> 3 == number:
                    yield data[i:i + size]
                i += size
            elif wire == 0:
                varint()
            elif wire in (1, 5):
                i += 8 if wire == 1 else 4
            else:
                return
    except IndexError:
        return


def _file_uri(data):
    """The local path in a file:// URI, else ""."""
    text = bytes(data).decode("utf-8", "replace")
    if not text.startswith("file://"):
        return ""
    local = unquote(urlsplit(text).path)
    return local[1:] if re.match(r"/[A-Za-z]:", local) else local


def summaries(root):
    """{session id: (title, workspace)} from the title index Antigravity keeps beside its conversations
    (*_summaries_proto.pb): the IDE's own titles, read from disk, no RPC and no token."""
    found = {}
    for index in sorted(root.glob("*_summaries_proto.pb")):
        try:
            data = index.read_bytes()
        except OSError:
            continue
        for entry in _pb_strings(data, 1):
            sid = bytes(next(_pb_strings(entry, 1), b"")).decode("utf-8", "replace")
            for value in _pb_strings(entry, 2):
                title = bytes(next(_pb_strings(value, 1), b"")).decode("utf-8", "replace")
                uris = (_file_uri(u) for w in _pb_strings(value, 9) for u in _pb_strings(w, 1))
                if sid:
                    found[sid] = title, next((u for u in uris if u), "")
    return found


def db_workspace(path):
    """The workspace folder Antigravity stored in a conversation .db (read-only), else ""."""
    try:
        with connect(path) as con:
            row = con.execute("SELECT data FROM trajectory_metadata_blob WHERE id='main'").fetchone()
    except (sqlite3.Error, OSError, ValueError):
        return ""
    for workspace in _pb_strings(bytes(row[0]) if row and row[0] else b"", 1):
        for uri in _pb_strings(workspace, 1):
            if local := _file_uri(uri):
                return local
    return ""


def antigravity(home):
    stores = [(name, home / ".gemini" / folder) for name, folder in (
        ("antigravity", "antigravity"), ("antigravity", "antigravity-ide"), ("agy", "antigravity-cli"))]
    transcripts = {}
    inventory = {}
    titles = {}
    for source, root in stores:
        titles.update({(source, sid): value for sid, value in summaries(root).items()})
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
        db = inventory.get((source, sid))
        title, workspace = titles.get((source, sid), ("", ""))
        if db is not None and db.suffix == ".db":
            workspace = db_workspace(db) or workspace
        yield Session(source, sid, match[1] if match else db, title, available=bool(match), project=workspace)


def chat_sessions(path):
    def records(data):
        if not isinstance(data, list):
            raise ValueError("expected an array of exported conversations")
        for row in data:
            sid = row.get("conversation_id") or row.get("id")
            if not sid or not isinstance(row.get("mapping"), dict):
                raise ValueError("unrecognized ChatGPT conversation")
            yield Session("chatgpt", sid, path, row.get("title") or "", chat=row,
                          project=row.get("project_name") or row.get("project_id") or "",
                          activity=row.get("update_time") or row.get("create_time"))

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
                columns = {row[1] for row in con.execute("PRAGMA table_info(sessions)")}
                project = "started_in" if "started_in" in columns else "NULL"
                changed = "updated_at" if "updated_at" in columns else "NULL"
                query = f"SELECT id,title,{project},{changed} FROM sessions ORDER BY id"
                for sid, title, cwd, updated in con.execute(query):
                    yield Session("gorilla-opencode", sid, db, title or "", project=cwd or "", activity=updated)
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


def messages(session, dialogue=False):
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
                if dialogue and msg["author"]["role"] not in ("user", "assistant"):
                    continue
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
                if dialogue and role not in ("user", "assistant"):
                    continue
                body = []
                for part in redact(json.loads(parts)):
                    if dialogue and part.get("type") != "text":
                        continue
                    data = part.get("data")
                    if isinstance(data, dict) and part.get("type") == "text":
                        data = data.get("text", data.get("Text", data))
                    body.append(display(data) if part.get("type") == "text" else
                                f"{part.get('type')}\n{json.dumps(data, ensure_ascii=False, indent=2)}")
                if body:
                    yield role, ts, "\n\n".join(body)
    else:
        with session.path.open("rb") as stream:
            remaining = session.snapshot_bytes if session.snapshot_bytes is not None else os.fstat(stream.fileno()).st_size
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
                    if dialogue and (item.get("type") != "message" or item.get("role") not in ("user", "assistant")):
                        continue
                    if item.get("type") == "message":
                        yield item["role"], row.get("timestamp"), display(item.get("content", []))
                    elif item.get("type") != "reasoning":
                        yield item.get("type", "item"), row.get("timestamp"), display(redact(item))
                else:
                    fields = ("response", "content", "text", "message", "tool_calls", "tool_result", "output")
                    if dialogue:
                        if kind not in ("USER_INPUT", "PLANNER_RESPONSE"):
                            continue
                        fields = fields[:4]
                    body = "\n\n".join(display(redact(row[k])) for k in fields if row.get(k))
                    if body:
                        yield kind, row.get("created_at"), body


def render(session, records=None):
    lines = [f"# {redact_text(session.title) or session.source}", "", f"Session: {session.source} / {session.sid}", ""]
    count = 0
    for role, timestamp, body in messages(session) if records is None else records:
        if isinstance(timestamp, (int, float)):
            timestamp = datetime.fromtimestamp(timestamp, timezone.utc).isoformat()
        # A transcript can contain remote images or active HTML. Render its body as literal text.
        literal = "\n".join("    " + line for line in redact_text(body).splitlines())
        lines.extend([f"## {role} {timestamp or ''}".rstrip(), "", literal, ""])
        count += 1
    if not count:
        raise ValueError("no readable messages in the selected session")
    return "\n".join(lines)


def autoexport(source, sid, transcript, home):
    """The current session as redacted Markdown in <Desktop>/Review, rewritten at each stop, so the copy exists before
    the owner closes it (row 72). No Desktop folder: nothing. -> the file, else None."""
    desktop = Path(home) / "Desktop"
    if not desktop.is_dir():
        return None
    safe = re.sub(r"[^A-Za-z0-9_-]+", "", str(sid))[:64]
    if not safe or not Path(transcript).is_file():
        return None
    text = render(Session(source, sid, Path(transcript)))
    folder = desktop / "Review"
    folder.mkdir(exist_ok=True)
    out = folder / f"{source}-{safe}.md"
    temp = folder / f".{safe}.tmp"
    temp.write_bytes(text.encode("utf-8"))
    heldfile.replace_quiet(temp, out)
    return out


def name_antigravity(sessions):
    """Antigravity keeps no title file: take it from the transcript, as select does."""
    from .session_selection import evidence
    for session in sessions:
        if session.source in ("antigravity", "agy") and session.available and not session.title:
            try:
                evidence(session)
            except (ValueError, KeyError, TypeError, AttributeError, OSError):
                pass  # an unreadable transcript stays listed without a title
            session.snapshot_bytes = None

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
    from . import session_selection
    session_selection.register(subs)
    find = subs.add_parser("find", help="list sessions by ID or title")
    find.add_argument("query", nargs="?", default="")
    find.add_argument("--text", action="store_true", help="also search readable message bodies")
    export = subs.add_parser("export", help="write one exact ID to a new Markdown file")
    export.add_argument("id")
    export.add_argument("--out", required=True, type=Path)
    for sub in (find, export):
        sub.add_argument("--source", choices=SOURCES + HUB_ONLY)
        sub.add_argument("--chatgpt", type=Path, help="downloaded ChatGPT export ZIP or conversations JSON")
        sub.add_argument("--database", type=Path, help="custom Gorilla OpenCode database")
    # The top help lists every subcommand's options, so one --help shows the whole command (card check reads it).
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = "".join(sub.format_usage() for sub in subs.choices.values())
    args = parser.parse_args(argv)
    try:
        if args.action in ("select", "guide"):
            return session_selection.run(args)
        if args.action in ("find", "export") and args.source in HUB_ONLY:
            from .sessioncontrol import engine as hub          # the Rust reader answers, the old one only as fallback
            if args.action == "find":
                return hub.agent_sessions_main(["find", args.query, "--agent", args.source] + (["--text"] if args.text else []))
            return hub.agent_sessions_main(["export", args.id, "--agent", args.source, "--out", str(args.out)])
        sessions = sorted(discover(args), key=lambda s: (s.source, s.sid, str(s.path)))
        if args.action == "find":
            name_antigravity(sessions)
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
        name_antigravity(matches)
        publish(args.out, render(matches[0]))
        print(f"Exported {args.out}")
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, sqlite3.Error, zipfile.BadZipFile) as exc:
        print(f"session-review: {exc}", file=sys.stderr)
        return 1
