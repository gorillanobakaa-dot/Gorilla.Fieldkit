# Version: 1.0.0 · updated 26-12-20
"""A stuck command is not a watcher (plan G15.4; mistake zero.stuck-command-as-watcher).

The Stop hook may let a turn end on a background command only when that command can still wake the session: a real
waiter (`fieldkit task watch`, `fieldkit ship ci-wait`, `fieldkit wait --until ... --timeout S`) or a command whose
output file changed in the last 10 minutes. A plain command (commit, push, merge, build) is work: if it hangs, no
notification ever comes. Then the hook refuses once with one NEXT line naming a waiter that gives up and wakes the
session. Nothing here kills or cancels anything (rules LONG HORIZON): only the waiter gives up. Plain code, no model.
"""
import json
import os
import re
from pathlib import Path

FRESH_S = 600
WAIT_TIMEOUT_S = 900
WAITER = re.compile(r"(?:\bfieldkit\b|\bfk\b)\s+(?:task\s+watch|ship\s+ci-wait|wait\b.*--timeout)", re.I)
WAITER_PY = re.compile(r"-m\s+fieldkit\s+(?:task\s+watch|ship\s+ci-wait|wait\b.*--timeout)", re.I)
OUT_PATH = re.compile(r"[A-Za-z]:[\\/][^\s\"'<>|]+?\.output|/[^\s\"'<>|]+?\.output")


def is_waiter(command):
    """True for a command that only waits and gives up by itself (`fieldkit wait` needs its --timeout)."""
    c = command or ""
    return bool(WAITER.search(c) or WAITER_PY.search(c))


def counts_as_watcher(command, out_mtime, now):
    """A real waiter, or a command whose output file changed within FRESH_S seconds."""
    if is_waiter(command):
        return True
    return out_mtime is not None and now - out_mtime <= FRESH_S


def refusal(stuck):
    """-> the one-line reason for the Stop hook; STUCK is the list of work commands that count for nothing."""
    first = (stuck[0] or "").strip().splitlines()[0][:80] if stuck else "work"
    check = f"the work finished: {first}"
    return (f"STUCKWATCH: {len(stuck)} background command(s) are work, not a watcher (no output for "
            f"{FRESH_S // 60} min); if one hangs nothing wakes this session. "
            f'NEXT: python -m fieldkit wait --until "{check}" --timeout {WAIT_TIMEOUT_S}')


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(_text(c.get("text") if isinstance(c, dict) and "text" in c else c.get("content", "")
                              if isinstance(c, dict) else c) for c in content)
    return ""


def background_commands(transcript):
    """-> [(command, output_path)] of this session's background commands not yet reported finished."""
    pending, done = {}, set()
    try:
        lines = Path(transcript).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for ln in lines:
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        msg = d.get("message") or {}
        cont = msg.get("content")
        if not isinstance(cont, list):
            cont = [{"type": "text", "text": cont}] if isinstance(cont, str) else []
        for c in cont:
            if not isinstance(c, dict):
                continue
            inp = c.get("input") or {}
            if c.get("type") == "tool_use" and inp.get("run_in_background"):
                pending[c.get("id")] = {"cmd": str(inp.get("command", "")), "out": None}
            elif c.get("type") == "tool_result" and c.get("tool_use_id") in pending:
                m = OUT_PATH.search(_text(c.get("content")))
                pending[c["tool_use_id"]]["out"] = m.group(0) if m else None
            elif c.get("type") == "text" and "task-notification" in str(c.get("text")):
                done.update(OUT_PATH.findall(str(c.get("text"))))
    return [(p["cmd"], p["out"]) for p in pending.values() if p["out"] not in done]


def check(transcript, now=None, commands=None, mtime=None):
    """-> [reason] when background commands run but none of them is a watcher; [] otherwise (also with none at all:
    the job check in watchguard owns that case)."""
    import time
    now = time.time() if now is None else now
    cmds = background_commands(transcript) if commands is None else commands
    if not cmds:
        return []
    mt = mtime or (lambda p: os.path.getmtime(p) if p and os.path.exists(p) else None)
    if any(counts_as_watcher(c, mt(o), now) for c, o in cmds):
        return []
    return [refusal([c for c, _ in cmds])]
