"""What an Antigravity session reads: a large read gets the outline of the file, and a rotation says what was read (A5).

Antigravity does not summarize itself, so every line a session reads stays in its context until it is rotated, and the
successor starts without it. Measured on 2026-12-08 over nine sessions of one job: file reads were most of the context,
and 45 % of the characters read had already been read by an earlier session of the same job.

- `refusal(payload)`: the guard's PreToolUse asks it. A `read_file` / `view_file` of more than LIMIT characters is
  answered with the outline of the file and its line numbers. A narrower read passes, so every part of a file can be read. Antigravity also walks through
  a whole file in consecutive ranges: when the reads of one file reach PAGED characters, one call is refused, once.
- `files_read(transcript)` and `brief_section(...)`: the part of the handover brief about files.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

TOOLS = {"read_file", "view_file"}
from ..tokens.read_guard import LIMITS as _LIMITS   # the one rule file: fieldkit/tokens/read_guard.yaml
from ..core import heldfile

LIMIT = _LIMITS["limit"]      # characters one read may bring into the context (about 2,000 tokens)
PAGED = _LIMITS["paged"]      # characters of one file in one session before the session is told, once
FEW_LINES = _LIMITS["few_lines"]   # a read this short always passes: very long lines cannot be split by a line range
MAX_FILE = _LIMITS["max_file"]     # a larger file is not opened by the hook
OUTLINE_ROWS, OUTLINE_WIDTH = 60, 110
LEARNED_CHARS, EARLIER_CHARS, EARLIER_ROWS, FILES = 4_000, 1_200, 3, 15

_CODE = re.compile(
    r"^\s{0,8}(?:(?:pub(?:\([^)]*\))?|export|default|async|static|unsafe|const|public|private|protected|abstract|final)\s+)*"
    r"(?:def|class|fn|func|function|struct|enum|trait|impl|mod|interface|type|macro_rules!)\b")
_HEADING = re.compile(r"^#{1,4}\s+\S")
_TOP_KEY = re.compile(r"^(?:- )?[A-Za-z_][\w .-]*\s*[:=]|^\[")


def _arg(args, *names):
    low = {str(k).lower(): v for k, v in (args or {}).items()}
    value = next((low[n] for n in names if low.get(n) not in (None, "")), None)
    while isinstance(value, str) and value[:1] == '"':           # the transcript keeps each argument as JSON text
        try:
            value = json.loads(value)
        except ValueError:
            break
    return value


def _num(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def target(args):
    """-> (path, first line or None, last line or None) of a read call."""
    return (str(_arg(args, "path", "absolutepath", "file_path") or ""), _num(_arg(args, "startline", "start_line")),
            _num(_arg(args, "endline", "end_line")))


def outline(lines, name=""):
    """-> ["line: text"] for the headings or definitions of a file, at most OUTLINE_ROWS, spread over the whole file."""
    suffix = Path(name).suffix.lower()
    pattern = (_HEADING if suffix in (".md", ".markdown") else
               _TOP_KEY if suffix in (".yaml", ".yml", ".toml", ".ini", ".json") else _CODE)
    rows = [(i, text) for i, text in enumerate(lines, 1) if pattern.match(text)]
    if len(rows) > OUTLINE_ROWS:
        rows = [rows[k * len(rows) // OUTLINE_ROWS] for k in range(OUTLINE_ROWS)]
    return [f"{i}: {text.strip()[:OUTLINE_WIDTH]}" for i, text in rows]


def _paged(conversation, path, size):
    """Count `size` characters read from `path` in this conversation. -> the total, once, when it passes PAGED; else 0."""
    if not conversation:
        return 0
    from ..core.settings import state_root
    root = os.environ.get("FIELDKIT_ROTATE_DIR") or (state_root(Path(__file__).resolve().parents[2]) / "state" / "rotate")
    file = Path(root) / "reads" / (re.sub(r"[^\w-]", "_", str(conversation)) + ".json")
    key = os.path.normcase(os.path.abspath(path))
    try:
        seen = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    seen = seen if isinstance(seen, dict) else {}
    rec = seen.get(key) or {"chars": 0, "told": False}
    total = rec["chars"] + size
    tell = total > PAGED and not rec["told"]
    seen[key] = {"chars": rec["chars"] if tell else total, "told": rec["told"] or tell}
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_name(f"{file.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(seen), encoding="utf-8")
        heldfile.replace_quiet(tmp, file)
    except OSError:
        return 0                                       # not recorded as told, so it would be refused again: let it pass
    return total if tell else 0


def refusal(payload):
    """PreToolUse: -> the outline that answers a read of more than LIMIT characters, or None (the read passes)."""
    call = (payload or {}).get("toolCall") or {}
    if str(call.get("name") or "").lower() not in TOOLS:
        return None
    path, first, last = target(call.get("args"))
    file = Path(path)
    try:
        if not path or not file.is_file() or not LIMIT < file.stat().st_size <= MAX_FILE:
            return None
        raw = file.read_bytes()
    except OSError:
        return None
    if b"\0" in raw[:4096] or raw[:5] == b"%PDF-":
        return None
    lines = raw.decode("utf-8", "replace").splitlines()
    first = max(1, first or 1)
    last = min(len(lines), last or len(lines))
    part = lines[first - 1:last]
    size = sum(len(x) + 1 for x in part)
    if len(part) <= FEW_LINES:
        return None
    if size <= LIMIT:
        total = _paged((payload or {}).get("conversationId"), path, size)
        return total and (f"READING THE WHOLE FILE IN PIECES: with this read you would have {total} characters of "
                          f"{file.name} in this session. Search for the place instead: `fieldkit size find \"{file.parent}\" "
                          f"--name \"{file.name}\" --grep WORDS`. If the current step needs these lines, make the same "
                          "call again: it passes, and this file is not refused for this reason again.") or None
    fits = max(FEW_LINES, len(part) * LIMIT // size)
    rows = outline(lines, path)
    return (f"READ TOO LARGE: lines {first}-{last} of {file.name} are {size} characters, and what you read stays in this "
            f"session until it is rotated. Read only the part the current step needs, with StartLine and EndLine (about "
            f"{fits} lines fit), or find the place with `fieldkit size find \"{file.parent}\" --name \"{file.name}\" --grep WORDS`. Do not read the "
            f"whole file in pieces. The file has {len(lines)} lines"
            + (". Outline:\n" + "\n".join(rows) if rows else " and no headings or definitions to list."))


def claude_refusal(payload):
    """PreToolUse of Claude Code (G13.4): the same guard for its `Read` tool (file_path, offset, limit). -> text or None."""
    if str((payload or {}).get("tool_name") or "").lower() != "read":
        return None
    args = (payload or {}).get("tool_input") or {}
    first, size = _num(args.get("offset")), _num(args.get("limit"))
    call = {"name": "read_file", "args": {"path": args.get("file_path") or "", "startline": first,
                                           "endline": (first or 1) + size - 1 if size else None}}
    why = refusal({"toolCall": call, "conversationId": payload.get("session_id")})
    return why.replace("StartLine and EndLine", "offset and limit") if why else None


def files_read(transcript):
    """-> {path: [(first, last)]} of every read in an Antigravity transcript; (None, None) is a read without a range."""
    out = {}
    if not transcript:
        return out
    log = Path(transcript)
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "read_file" not in line and "view_file" not in line:
                    continue
                try:
                    calls = json.loads(line).get("tool_calls") or []
                except (ValueError, AttributeError):
                    continue
                for call in calls:
                    if isinstance(call, dict) and str(call.get("name") or "").lower() in TOOLS:
                        path, first, last = target(call.get("args"))
                        if path:
                            out.setdefault(path, []).append((first, last))
    except OSError:
        return out
    return out


def _ranges(spans):
    if any(first is None and last is None for first, last in spans):
        return "whole"
    return ", ".join(f"{first or 1}-{last or 'end'}" for first, last in sorted(set(spans), key=lambda s: s[0] or 1)[:6])


def _clip(text, size):
    text = str(text or "").strip()
    return text if len(text) <= size else text[:size - 3].rstrip() + "..."


def brief_section(transcript, learned="", earlier=()):
    """The brief's part about files: what was learned from them, here and in earlier sessions, and what was read.
    `earlier` is [(session, learned)], oldest first."""
    out = ["\nWORK ON THE FIRST ITEM OF Next ONLY. Read what that item needs, change it and commit it before you read "
           "anything for the next item. A session that reads for every item first is full before it changes a file."]
    learned = "" if str(learned or "").strip() == "-" else learned
    if str(learned or "").strip():
        out.append("Learned from the files (do not read them again for this):\n" + _clip(learned, LEARNED_CHARS))
    old = [(s, t) for s, t in earlier if str(t or "").strip() not in ("", "-")][-EARLIER_ROWS:]
    if old:
        out.append("Learned in earlier sessions of this job:\n"
                   + "\n".join(f"- [{str(s)[:8]}] {_clip(t, EARLIER_CHARS)}" for s, t in old))
    files = sorted(files_read(transcript).items(), key=lambda x: -len(x[1]))
    if files:
        rows = [f"- {path} ({_ranges(spans)})" for path, spans in files[:FILES]]
        if len(files) > FILES:
            rows.append(f"- and {len(files) - FILES} more")
        out.append("Files the last session read (lines). Open one again only to change it, and only the lines you need:\n"
                   + "\n".join(rows))
    return "\n".join(out) + "\n"
