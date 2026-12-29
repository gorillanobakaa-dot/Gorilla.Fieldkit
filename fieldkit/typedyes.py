"""A yes the person typed by hand in the chat closes the inbox item (G19.534).

The inbox tool itself reads the person's own message from the Claude Code session record on disk. Never counted: a
message an AI wrote, a tool result, a voice call, pasted text, a side chain or a message not marked human. Other
agents keep no record this reads: they get a plain refusal that names the key press (`fk inbox show N`, then a)."""
import json
import re
import time
from pathlib import Path

WINDOW_S = 6 * 3600
VOICE = re.compile(r"spoken on a voice call", re.I)
PASTE = re.compile(r"<pasted_content|<system-reminder|<tool_result|<function_results", re.I)


def _said(rec):
    """-> the plain text of a message the person typed, or None for every other kind of record."""
    if rec.get("type") != "user" or rec.get("isSidechain") or rec.get("isMeta"):
        return None
    if (rec.get("origin") or {}).get("kind") != "human" or rec.get("turnOrigin", "human") != "human":
        return None
    c = (rec.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(b.get("type") != "text" for b in c if isinstance(b, dict)) or not all(isinstance(b, dict) for b in c):
            return None
        c = "\n".join(b.get("text", "") for b in c)
    if not isinstance(c, str) or VOICE.search(c) or PASTE.search(c):
        return None
    return c


def yes_words(n):
    return re.compile(rf"^\s*(?:i\s+)?approve\s+(?:item\s+)?#?{int(n)}\s*[.!]?\s*$", re.I)


def typed_yes(n, files=None, now=None, window=WINDOW_S):
    """True when the person's own newest messages (inside `window` seconds) hold 'approve N' or 'I approve N'."""
    now = time.time() if now is None else now
    if files is None:
        files = Path.home().glob(".claude/projects/*/*.jsonl")
    want = yes_words(n)
    for f in files:
        try:
            if now - Path(f).stat().st_mtime > window:
                continue
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if "pprove" not in line:
                        continue
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    t = _said(rec)
                    if t is not None and want.match(t):
                        return True
        except OSError:
            continue
    return False
