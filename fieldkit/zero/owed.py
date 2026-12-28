"""What Zero still owes when it ends a turn (G19.460).

2026-12-27 18:54-19:26: Zero ended its turn with two steps of its own task list not begun ("stop the look for free
places resting", "write the open findings into the plan") and stood idle for 32 minutes; a check it waited for could
have run beside that work. The stop hook let it pass: the permanent Zero is exempt from the end check of a worker (a
pull request left open), and nothing else read what Zero itself had said it would do.

The rule: the task list a session keeps is its own word. A step on it that is not done when the turn ends refuses the
stop ONCE, with the steps named. The second stop passes (the hook's own `stop_hook_active`), so nothing loops and a step
that really waits for a person or a running check can be left: the session says which. Nothing is judged on time.

The list is read from the session's own record (the last part of it: a record of months is never read whole). Each
agent writes its list its own way; `PLAN_TOOLS` names the tools that carry one. An agent with no such tool owes nothing
here (its end check is the worker one).
"""
import json
from pathlib import Path

PLAN_TOOLS = ("update_plan", "TodoWrite")   # the end of a tool's name: Claude desktop's task list, Claude Code's own
TAIL_BYTES = 3_000_000                      # the newest part of the record; a list older than that is not this turn's
DONE = "completed"


def _apply(items, inp):
    """One call of the list tool on the list so far -> the list after it."""
    new = inp.get("items") or inp.get("todos")
    if new:
        return [{"content": str(x.get("content") or ""), "status": str(x.get("status") or "pending")}
                for x in new if isinstance(x, dict)]
    _finish(items, inp)
    _begin(items, inp)
    return items


def _finish(items, inp):
    """The steps a call closes: the ones it numbers, and on `advance` the one in work."""
    for n in inp.get("done") or []:
        if isinstance(n, int) and 0 < n <= len(items):
            items[n - 1]["status"] = DONE
    for x in items if inp.get("advance") else []:
        if x["status"] == "in_progress":
            x["status"] = DONE


def _begin(items, inp):
    """The step a call starts: the one it numbers, else on `advance` the first that waits."""
    start = inp.get("start")
    if isinstance(start, int) and 0 < start <= len(items):
        items[start - 1]["status"] = "in_progress"
        return
    waits = [x for x in items if x["status"] == "pending"] if inp.get("advance") else []
    if waits:
        waits[0]["status"] = "in_progress"


def _parts(line):
    """The parts of one record line's message; [] for a line that is no JSON (the cut first line) or has no list."""
    try:
        content = (json.loads(line).get("message") or {}).get("content")
    except ValueError:
        return []
    return [x for x in content if isinstance(x, dict)] if isinstance(content, list) else []


def _codex_call(line):
    """-> the input of a Codex `update_plan` call on one rollout line (its steps are `plan`: step/status), or None."""
    try:
        pay = json.loads(line).get("payload") or {}
        args = json.loads(pay.get("arguments") or "{}") if pay.get("name") == "update_plan" else {}
    except (ValueError, AttributeError):
        return None
    steps = args.get("plan") if isinstance(args, dict) else None
    if not isinstance(steps, list):
        return None
    return {"items": [{"content": x.get("step"), "status": str(x.get("status") or "pending")}
                      for x in steps if isinstance(x, dict)]}


def _inputs(line):
    """The list-tool inputs one record line carries: a Codex `update_plan` call, or Claude tool_use parts."""
    if b'"function_call"' in line and b'"update_plan"' in line:
        call = _codex_call(line)
        return [] if call is None else [call]
    if b'"tool_use"' not in line:
        return []
    return [p.get("input") or {} for p in _parts(line)
            if p.get("type") == "tool_use" and str(p.get("name") or "").endswith(PLAN_TOOLS)]


def _calls(lines):
    """The list-tool calls of a session record, oldest first."""
    for line in lines:
        yield from _inputs(line)


def steps_left(transcript, tail=TAIL_BYTES):
    """-> the steps of the session's task list that are not done, in order; [] when it keeps no list or cannot be read."""
    try:
        with open(Path(transcript), "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail))
            lines = f.read().splitlines()
    except OSError:
        return []
    items = []
    for inp in _calls(lines):
        items = _apply(items, inp)
    return [x["content"] for x in items if x["status"] != DONE]


def refusal(transcript):
    """-> the words that send a stopping Zero back to its list, or ""."""
    left = steps_left(transcript)
    if not left:
        return ""
    named = "; ".join(left[:4]) + (f"; and {len(left) - 4} more" if len(left) > 4 else "")
    return (f"STEPS LEFT: {len(left)} step(s) of your own task list are not done: {named}. Do not end the turn to wait: "
            "start a wait in the background and begin the next step now. A step that cannot go on without the owner or "
            "a running check: say which one and why in your answer, then stop again (the second stop passes).")
