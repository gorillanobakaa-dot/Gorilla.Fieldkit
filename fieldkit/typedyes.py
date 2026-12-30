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


def _text(rec):
    """-> the message's plain text when it holds text blocks only, else None."""
    c = (rec.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    if not isinstance(c, list) or not all(isinstance(b, dict) and b.get("type") == "text" for b in c):
        return None
    return "\n".join(b.get("text", "") for b in c)


def _said(rec):
    """-> the plain text of a message the person typed, or None for every other kind of record."""
    own = rec.get("type") == "user" and not rec.get("isSidechain") and not rec.get("isMeta")
    human = (rec.get("origin") or {}).get("kind") == "human" and rec.get("turnOrigin", "human") == "human"
    t = _text(rec) if own and human else None
    return None if t is None or VOICE.search(t) or PASTE.search(t) else t


def yes_words(n):
    return re.compile(rf"^\s*(?:i\s+)?approve\s+(?:item\s+)?#?{int(n)}\s*[.!]?\s*$", re.I)


def _lines(f, now, window):
    """The lines of one record file that mention an approval; nothing when it is old or unreadable."""
    try:
        if now - Path(f).stat().st_mtime > window:
            return
        with open(f, encoding="utf-8", errors="replace") as fh:
            yield from (ln for ln in fh if "pprove" in ln)
    except OSError:
        return


def _typed(line, want):
    try:
        t = _said(json.loads(line))
    except ValueError:
        return False
    return t is not None and bool(want.match(t))


def typed_yes(n, files=None, now=None, window=WINDOW_S):
    """True when the person's own newest messages (inside `window` seconds) hold 'approve N' or 'I approve N'."""
    now = time.time() if now is None else now
    files = Path.home().glob(".claude/projects/*/*.jsonl") if files is None else files
    want = yes_words(n)
    return any(_typed(ln, want) for f in files for ln in _lines(f, now, window))


def answer(n, root=None, say=print):
    """-> the review's result when the person typed 'approve N' in the chat (an agent's window, no second window),
    else None: the caller goes on as before."""
    from . import review
    if review.can_ask():
        return None
    if not typed_yes(n):
        if not any(Path.home().glob(".claude/projects/*/*.jsonl")):
            say(review._w("typed_no_record", n=n))
        return None
    got = [e for e in review.entries(root) if e["type"] == "inbox" and e["raw"]["n"] == n]
    if not got:
        return None
    say(review._w("typed_yes", n=n))
    return review.apply(got, "a", "", root, None, say)
