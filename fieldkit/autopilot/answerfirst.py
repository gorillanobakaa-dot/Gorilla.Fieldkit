"""A question asked while the AI works is answered first (plan G19.485, owner 2026-12-28).

The owner asked which models were in use while Zero worked, and waited 12 minutes for two sentences. The prompt hook
marks a person's message that arrives mid-work (the transcript ends in a tool call or its result, not in words). The tool
hook allows ONE look-up call after the mark and refuses the next until the AI has written words to the person. Every
hook adapter shares it (room.py marks, claude_hook.py and toolrouter-style callers ask `refusal`). Never raises.

Words the person sees are an answer in whatever form the program stored them (owner 2026-12-31: "you answer 2 twice, but
the gate don't see the answer"). Claude Code writes a note it shows before a tool call as a `thinking` block WITH words;
hidden reasoning is stored empty (28-31 December, 1,791 transcripts: 684 with words, 21,620 empty). A program that stores
its hidden reasoning in full opens the gate early: the harmless side. A background job has no person waiting, so
nothing is marked there."""
import json
import os
import re
import sys
from pathlib import Path

OVERRIDE = "override answer-first"                       # the command that lifts the gate
LOOKUPS = 1                                              # look-up calls allowed before the answer
WORDS = "Answer the person now, then go on: write your answer to their question in words, then continue the work."


def _mark_file(session):
    # the same folder as hardlines.STATE, read here so an allowed call never imports hardlines (and its plan readers)
    loaded = sys.modules.get("fieldkit.autopilot.hardlines")      # already loaded: its STATE (a test or a caller may set it)
    state = loaded.STATE if loaded else os.environ.get("FIELDKIT_AUTOPILOT_STATE") or (Path.home() / ".fieldkit" / "autopilot")
    return Path(state) / "answerfirst" / (re.sub(r"[^\w.-]", "_", str(session)) + ".json")


def _entries_from(path, start=0):
    """Transcript entries from byte `start` on (one portion, never the whole file)."""
    with open(path, "rb") as f:
        f.seek(start)
        for line in f.read().splitlines():
            try:
                yield json.loads(line)
            except ValueError:
                continue


def _kind(e):
    """'text' (the AI wrote words the person sees), 'tool' (a tool call or its result), or ''."""
    content = (e.get("message") or {}).get("content")
    parts = [c for c in content if isinstance(c, dict)] if isinstance(content, list) else []
    if e.get("type") == "assistant" and _has_words(content, parts):
        return "text"
    return "tool" if {c.get("type") for c in parts} & {"tool_use", "tool_result"} else ""


def _has_words(content, parts):
    if isinstance(content, str):
        return bool(content.strip())
    return any(str(c.get("text") or c.get("thinking") or "").strip() for c in parts)


def _background():
    """True in a job that runs with no person at the screen (set by job.py and run.py for their workers)."""
    return bool(os.environ.get("FIELDKIT_JOB_DIR") or os.environ.get("FIELDKIT_AUTOPILOT"))


def _mid_work(path):
    """True when the newest entry that says anything is a tool call or result."""
    size = os.path.getsize(path)
    for e in reversed(list(_entries_from(path, max(0, size - 200_000)))):
        k = _kind(e)
        if k:
            return k == "tool"
    return False


def mark(call, event):
    """UserPromptSubmit: note a person's message that arrives mid-work, or clear the note."""
    if event != "UserPromptSubmit" or _background():
        return
    try:
        from ..tokens.rotate import owner_turn
        path = call["transcript_path"]
        sid = call.get("session_id") or "none"
        f = _mark_file(sid)
        if owner_turn(call) and _mid_work(path):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"pid": os.getpid(), "at": os.path.getsize(path), "calls": 0}), encoding="utf-8")
        elif f.exists():
            f.unlink()
    except Exception:  # noqa: BLE001 - a courtesy mark never breaks the session's hook
        pass


def refusal(call) -> str:
    """PreToolUse: "" to allow, else the plain refusal (one look-up call is allowed, the answer comes next)."""
    try:
        f = _mark_file(call.get("session_id") or "none")
        if not f.exists():
            return ""
        m = json.loads(f.read_text(encoding="utf-8"))
        if OVERRIDE in str((call.get("tool_input") or {}).get("command", "")):
            f.unlink()                                   # its own way out is never refused by the gate it lifts
            return ""
        if any(_kind(e) == "text" for e in _entries_from(call["transcript_path"], m["at"])):
            f.unlink()                                   # the person has their words
            return ""
        if m["calls"] < LOOKUPS:
            m["calls"] += 1
            f.write_text(json.dumps(m), encoding="utf-8")
            return ""
        return "ANSWER FIRST: the person asked a question while you worked and has had no words yet. " + WORDS
    except Exception:  # noqa: BLE001 - fail open: a broken mark must not stop the work
        return ""


def _minutes(a, b):
    from datetime import datetime
    return (datetime.fromisoformat(b.replace("Z", "+00:00")) - datetime.fromisoformat(a.replace("Z", "+00:00"))).total_seconds() / 60


def _step(e, last, pending):
    """One transcript entry: (new last kind, new pending time, minutes waited or None)."""
    k, at = _kind(e), e.get("timestamp")
    if e.get("type") == "user" and not k:
        return last, pending or (at if last == "tool" else None), None
    if k == "text" and pending and at:
        return k, None, _minutes(pending, at)
    return k or last, pending, None


def waits(path):
    """Minutes from each person's message that arrived mid-work to the AI's next words (G19.485 step 1).
    Reads the transcript line by line; a question never answered is not counted."""
    out, pending, last = [], None, ""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            last, pending, got = _step(e, last, pending)
            if got is not None:
                out.append(got)
    return out
