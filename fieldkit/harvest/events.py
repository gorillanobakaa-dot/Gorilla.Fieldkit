"""The one event schema of `fieldkit harvest`: every reader and every live hook writes exactly this.

    {id, agent, session, time, kind, text, result, exit, cwd, files, role, tool, source}

kind    command (a shell command), script (a script file or body), tool_call (another tool), edit (a file change),
        event (something that happened: a refusal, an error, a status), message (what a person or a model said)
time    UTC ISO 8601 ("2026-12-13T09:00:00Z"), "" when the store has none
text    the command, script, tool input or message; secrets are redacted before anything is written
result  what came back (cut to RESULT_MAX); exit: an int or None when the store does not say
role    user | assistant | system | "" (messages and calls); intent (stage D) needs it
id      content address of agent+session+time+kind+text+result: the same event read twice is one event
"""
from datetime import datetime, timezone

from ..capture import store as st

KINDS = ("command", "script", "tool_call", "edit", "event", "message")
FIELDS = ("id", "agent", "session", "time", "kind", "text", "result", "exit", "cwd", "files", "role", "tool", "source")
TEXT_MAX = 64 * 1024
RESULT_MAX = 8 * 1024


def iso(value):
    """An agent's timestamp (ISO text, epoch seconds or milliseconds) as UTC ISO; "" when it is not one."""
    if isinstance(value, bool) or value in (None, ""):
        return ""
    if isinstance(value, str):
        text = value.strip()
        try:
            value = float(text)
        except ValueError:
            try:
                d = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return ""
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if value > 1e14:                         # microseconds
        value /= 1e6
    elif value > 1e11:                       # milliseconds
        value /= 1e3
    try:
        return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return ""


def cut(text, limit):
    """Head and tail of a long text: the error is usually at the end."""
    if len(text) <= limit:
        return text
    head = limit // 3
    return text[:head] + "\n[...cut...]\n" + text[-(limit - head):]


def make(agent, session, kind, text="", time="", result="", exit=None, cwd="", files=(), role="", tool="", source=""):
    if kind not in KINDS:
        raise ValueError(f"unknown event kind: {kind}")
    text = cut(st.redact_text(str(text or "")), TEXT_MAX)
    result = cut(st.redact_text(str(result or "")), RESULT_MAX)
    e = {"agent": str(agent), "session": str(session or ""), "time": iso(time), "kind": kind, "text": text,
         "result": result, "exit": exit if type(exit) is int else None, "cwd": str(cwd or ""),
         "files": [str(f) for f in files or ()], "role": role, "tool": str(tool or ""), "source": str(source or "")}
    e["id"] = st.sha(st.canon([e["agent"], e["session"], e["time"], kind, text, result]))
    return {k: e[k] for k in FIELDS}
