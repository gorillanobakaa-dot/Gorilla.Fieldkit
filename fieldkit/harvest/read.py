"""fk harvest, stage B: read one store file into events (events.py). Formats: claude-jsonl, codex-rollout, copilot-events, gemini-json.
Unreadable lines are skipped, never fatal; secrets are redacted by events.make."""
import io
import json
from pathlib import Path

from . import events

def _lines(path):
    path = Path(path)
    if path.name.endswith(".zst"):
        from ..tokens.session_cost import _zstd_reader     # stdlib zstd on 3.14+, else the zstandard package
        unzst = _zstd_reader()
        if unzst is None:
            raise OSError("a .zst store file needs Python 3.14 or the zstandard package: " + path.name)
        yield from io.StringIO(unzst(path.read_bytes()).decode("utf-8", "replace"))
    else:
        with open(path, encoding="utf-8", errors="replace") as f:
            yield from f

def _json(lines):
    for n, line in enumerate(lines, 1):
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            yield n, obj

def _text(content):
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content or [] if isinstance(c, dict) and isinstance(c.get("text"), str))

def _kind(tool):
    t = tool.lower()
    if t in ("bash", "shell", "exec_command", "local_shell", "powershell"):
        return "command"
    return "edit" if t in ("edit", "write", "apply_patch", "multiedit") else "tool_call"

def read_claude(path):
    for n, o in _json(_lines(path)):
        m = o.get("message")
        if not isinstance(m, dict):
            continue
        base = dict(agent="claude", session=o.get("sessionId") or Path(path).stem, time=o.get("timestamp"),
                    cwd=o.get("cwd"), source=f"{path}:{n}")
        role, content = m.get("role", ""), m.get("content")
        if isinstance(content, str):
            yield events.make(kind="message", text=content, role=role, **base)
            continue
        for c in content or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "text":
                yield events.make(kind="message", text=c.get("text", ""), role=role, **base)
            elif c.get("type") == "tool_use":
                inp = c.get("input") or {}
                kind = _kind(c.get("name", ""))
                text = inp.get("command") if kind == "command" and isinstance(inp, dict) else json.dumps(inp, ensure_ascii=False)
                files = [inp[k] for k in ("file_path", "path") if isinstance(inp, dict) and isinstance(inp.get(k), str)]
                yield events.make(kind=kind, text=text, tool=c.get("name"), files=files, role=role, **base)
            elif c.get("type") == "tool_result":
                yield events.make(kind="event", text="tool_result", result=_text(c.get("content")), role=role, **base)

def read_codex(path):
    session = Path(path).name.split(".")[0]
    for n, o in _json(_lines(path)):
        p = o.get("payload") if isinstance(o.get("payload"), dict) else o
        if o.get("type") == "session_meta":
            session = p.get("id") or session
            continue
        base = dict(agent="codex", session=session, time=o.get("timestamp"), source=f"{path}:{n}")
        t = p.get("type")
        if t == "message":
            yield events.make(kind="message", text=_text(p.get("content")), role=p.get("role", ""), **base)
        elif t in ("function_call", "local_shell_call", "custom_tool_call"):
            args = p.get("arguments") or p.get("input") or p.get("action") or ""
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    pass
            cmd = (args.get("command") or args.get("cmd")) if isinstance(args, dict) else None
            if isinstance(cmd, list):
                cmd = " ".join(map(str, cmd))
            name = p.get("name") or "shell"
            kind = "command" if cmd else _kind(name)
            yield events.make(kind=kind, text=cmd or (args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)),
                              tool=name, role="assistant", **base)
        elif t in ("function_call_output", "custom_tool_call_output"):
            out = p.get("output")
            yield events.make(kind="event", text="tool_result", result=out if isinstance(out, str) else json.dumps(out), **base)

def read_copilot(path):
    """copilot-events: <session>/events.jsonl; user/assistant messages, tool starts (commands, edits), completions, errors."""
    session, cwd = Path(path).parent.name, ""
    for n, o in _json(_lines(path)):
        d = o.get("data") if isinstance(o.get("data"), dict) else {}
        t = o.get("type", "")
        if t == "session.start":
            session = d.get("sessionId") or session
            cwd = (d.get("context") or {}).get("cwd") or ""
            continue
        base = dict(agent="copilot", session=session, time=o.get("timestamp"), cwd=cwd, source=f"{path}:{n}")
        if t in ("user.message", "assistant.message"):
            if d.get("content"):
                yield events.make(kind="message", text=d["content"], role=t.split(".")[0], **base)
        elif t == "tool.execution_start":
            name, args = d.get("toolName") or "", d.get("arguments") or {}
            cmd = args.get("command") if isinstance(args, dict) else None
            kind = "command" if isinstance(cmd, str) else _kind(name)
            files = [args[k] for k in ("path", "file_path") if isinstance(args, dict) and isinstance(args.get(k), str)]
            yield events.make(kind=kind, text=cmd if isinstance(cmd, str) else json.dumps(args, ensure_ascii=False),
                              tool=name, files=files, role="assistant", **base)
        elif t == "tool.execution_complete":
            r = d.get("result")
            r = r.get("content", "") if isinstance(r, dict) else r
            yield events.make(kind="event", text="tool_result", result=r if isinstance(r, str) else json.dumps(r), **base)
        elif t == "session.error":
            yield events.make(kind="event", text="error", result=str(d.get("message", "")), **base)

def read_gemini(path):
    """gemini-json: Gemini CLI chats/session-*.json ({sessionId, messages: [{type, content, toolCalls}]}) or logs.json
    (a list of {sessionId, type, message, timestamp}). A whole-file JSON; a broken file yields nothing."""
    try:
        data = json.loads("".join(_lines(path)))
    except ValueError:
        return
    src = str(path)
    if isinstance(data, list):                      # logs.json: what the user typed
        for n, o in enumerate(data, 1):
            if isinstance(o, dict) and isinstance(o.get("message"), str):
                yield events.make(kind="message", text=o["message"], role="user" if o.get("type") == "user" else "assistant",
                                  agent="gemini", session=str(o.get("sessionId", "")), time=o.get("timestamp"),
                                  source=f"{src}:{n}")
        return
    if not isinstance(data, dict):
        return
    session = str(data.get("sessionId") or Path(path).stem)
    for n, m in enumerate(data.get("messages") or [], 1):
        if not isinstance(m, dict):
            continue
        base = dict(agent="gemini", session=session, time=m.get("timestamp") or data.get("startTime"), source=f"{src}:{n}")
        role = "user" if m.get("type") == "user" else "assistant"
        text = _text(m.get("content")) if not isinstance(m.get("content"), str) else m["content"]
        if text:
            yield events.make(kind="message", text=text, role=role, **base)
        for c in m.get("toolCalls") or []:
            if not isinstance(c, dict):
                continue
            name, args = c.get("name") or "", c.get("args") or {}
            cmd = args.get("command") if isinstance(args, dict) else None
            kind = "command" if isinstance(cmd, str) else _kind(name)
            files = [args[k] for k in ("file_path", "path", "absolute_path") if isinstance(args, dict) and isinstance(args.get(k), str)]
            res = c.get("resultDisplay") if c.get("resultDisplay") is not None else c.get("result")
            yield events.make(kind=kind, text=cmd if isinstance(cmd, str) else json.dumps(args, ensure_ascii=False),
                              tool=name, files=files, role="assistant",
                              result=res if isinstance(res, str) else json.dumps(res, ensure_ascii=False) if res else "", **base)

READERS = {"claude-jsonl": read_claude, "codex-rollout": read_codex, "copilot-events": read_copilot, "gemini-json": read_gemini}

def read(path, fmt):
    if fmt not in READERS:
        raise ValueError(f"no reader for format {fmt}; have: {', '.join(READERS)}")
    return READERS[fmt](path)
