"""The session mode (owner decision O4, 2026-11-22): how many agents a session may run, enforced at the tool layer.

The owner's five modes, word for word from the sabotage findings (sabotage-why-the-harness-failed.md):

    1  Economy         single agent, single model, zero sub-agents
    2  Time-Sensitive  max 6 total (3 agents and 3 sub-agents)
    3  Fast            max 1000 agents, sub-agents and swarms
    4  Single Player   (local active device only)  4a Economy, 4b Time-Sensitive (max 6), 4c Fast (max 1000)
    5  Multiplayer     (2 to 100 computers via a Zero coordinator)  5a Economy (zero sub-agents per node),
                       5b Time-Sensitive (max 6 per node), 5c Fast (max 1000)

Owner change 2026-12-03: in the Economy modes (1, 4a, 5a) a read/search sub-agent on the cheapest model is allowed
(Claude Code Explore on Haiku, Antigravity research on flash_lite), at most ECONOMY_SEARCHES per session: reading many
files on the session's own model costs more. Every other sub-agent is still refused there.

Owner change 2026-12-06 (subslots.py): in a Claude Code session the limit is on sub-agents RUNNING at once (Economy 1,
Time-Sensitive 2, Fast 4) and the Economy searches of one job cost at most 1 USD; ECONOMY_SEARCHES stays for the products
whose running sub-agents cannot be read. The caps on starts (6, 1000) stay as they are.

Economy is the default: no mode file means Economy, cap 0, before the model's first turn. The choice is one file per
session, state/mode/<session>.json, written by `fieldkit route choose --session-mode CODE`. The file carries the caps,
so the PreToolUse hook (fieldkit/autopilot/toolrouter.py) reads one small JSON and needs no yaml and no lifecycle
import (hook speed bar). The caps come from routing.yaml `session_modes` when the file is written. A rotated session and
a peer session inherit the file (rotate.handover and the link `ask` verb carry `mode_record()`).

Stdlib only: this module runs inside the hook.
"""
import json
import os
import re
import time
from pathlib import Path

#: code -> (scope, speed). The caps themselves are data (routing.yaml session_modes); CAPS is the fallback the file
#: writer uses when the yaml cannot be read, and the test pins both to the owner's numbers.
MODES = {
    "1": ("any", "economy"), "2": ("any", "time-sensitive"), "3": ("any", "fast"),
    "4a": ("single", "economy"), "4b": ("single", "time-sensitive"), "4c": ("single", "fast"),
    "5a": ("multiplayer", "economy"), "5b": ("multiplayer", "time-sensitive"), "5c": ("multiplayer", "fast"),
}
CAPS = {"economy": 0, "time-sensitive": 6, "fast": 1000}
DEFAULT = "1"
#: read/search sub-agents an Economy session may start (owner 2026-12-03)
ECONOMY_SEARCHES = 3
#: sub-agent kind -> the word its model must carry to count as the cheap search
CHEAP_SEARCH = {"explore": "haiku", "research": "flash_lite"}
QUESTION = "How would you like this session to be run?"
LABELS = {
    "1": "Economy: single agent, single model; only read/search sub-agents on the cheapest model",
    "2": "Time-Sensitive: max 6 total (3 agents and 3 sub-agents)",
    "3": "Fast: max 1000 agents, sub-agents and swarms",
    "4": "Single Player (local active device only): 4a Economy, 4b Time-Sensitive (max 6 total), 4c Fast (max 1000)",
    "5": "Multiplayer (2 to 100 computers via a Zero coordinator): 5a Economy (single agent, single model per node, "
         "only cheap read/search sub-agents), 5b Time-Sensitive (max 6 total per node), 5c Fast (max 1000)",
}
def readers_at_once(code):
    """G19.332: how many sub-agents the mode of ANOTHER session lets run at once (the guard's own number, never retyped)."""
    from . import subslots
    speed = MODES.get(str(code), MODES[DEFAULT])[1]
    return subslots.RUNNING[speed]


def order_line(code):
    """The line a writer of an order for another session prints beside any number of workers it names."""
    n = readers_at_once(code)
    return f"mode {code}: at most {n} reader{'s' if n != 1 else ''} at once; ask for no more, or the rest start one by one"


_ASKED = re.compile(r"\b(\d+)\s+(?:parallel\s+)?(?:readers?|workers?|sub-?agents?|helpers?)\b[^.\n]{0,40}?\b(?:at once|in parallel|at the same time|together)|"
                    r"\b(?:at once|in parallel)\b[^.\n]{0,20}?\b(\d+)\s+(?:readers?|workers?|sub-?agents?|helpers?)\b", re.I)


def order_refusal(text, code):
    """G19.332: -> a refusal when an order's text asks for more readers/workers at once than mode `code` lets run, else
    None. The guard stays as the owner set it; the writer is told the number that fits (readers_at_once)."""
    n = readers_at_once(code)
    for m in _ASKED.finditer(str(text or "")):
        asked = int(m.group(1) or m.group(2))
        if asked > n:
            return (f"ORDER ASKS {asked} AT ONCE: {order_line(code)}. Write the order for {n} at once "
                    f"(the guard is the owner's), then send it again.")
    return None


SAFE = re.compile(r"[^A-Za-z0-9._-]")


def mode_dir():
    env = os.environ.get("FIELDKIT_MODE_DIR")
    if env:
        return Path(env)
    from ..core import settings
    return Path(settings.state_root()) / "state" / "mode"


def session_id(call):
    """The session of a hook call: its session_id or conversationId, else the transcript's file stem, else env."""
    sid = str((call or {}).get("session_id") or (call or {}).get("conversationId") or "")
    if not sid:
        sid = Path(str((call or {}).get("transcript_path") or "")).stem
    return SAFE.sub("_", sid or os.environ.get("CLAUDE_SESSION_ID", "") or "unknown")[:80]


def _path(sid, suffix=".json"):
    return mode_dir() / (SAFE.sub("_", sid) + suffix)


def record(code, caps=None):
    """-> the mode file's content for a code. caps maps speed -> total cap (routing.yaml session_modes)."""
    code = str(code).strip().lower()
    if code == "4":
        code = "4a"
    if code == "5":
        code = "5a"
    if code not in MODES:
        raise ValueError(f"session mode is one of {', '.join(MODES)}")
    scope, speed = MODES[code]
    cap = int((caps or CAPS).get(speed, CAPS[speed]))
    return {"mode": code, "scope": scope, "speed": speed, "cap": cap, "per_node": scope == "multiplayer",
            "at": time.strftime("%Y-%m-%d %H:%M:%S")}


def default_record():
    d = record(DEFAULT)
    d["default"] = True
    return d


def current(sid):
    """-> the session's mode record. A missing or unreadable file is Economy (fail closed: the cheapest mode)."""
    try:
        d = json.loads(_path(sid).read_text(encoding="utf-8"))
        if d.get("mode") in MODES and isinstance(d.get("cap"), int):
            return d
    except (OSError, ValueError, TypeError):
        pass
    return default_record()


def asked(sid):
    return _path(sid).exists()


def write(sid, code, caps=None, second_search=False, search_spent=0.0):
    """second_search: the owner opened the second Economy search slot. search_spent: USD the job's earlier sessions spent
    on searches; choosing a mode again never lowers it."""
    rec = record(code, caps)
    before = max(float(search_spent or 0), float(current(sid).get("search_spent") or 0))
    if before > 0:
        rec["search_spent"] = round(before, 4)
    if second_search:
        rec["second_search"] = True
    p = _path(sid)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec), encoding="utf-8")
    return rec


def spawned(sid, suffix=".spawns"):
    try:
        return int(_path(sid, suffix).read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def count_spawn(sid, delta=1, suffix=".spawns"):
    try:
        p = _path(sid, suffix)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(spawned(sid, suffix) + max(1, int(delta))), encoding="utf-8")
    except OSError:
        pass


AGY_SPAWN_TOOLS = ("invoke_subagent", "run_workflow", "swarm")


def requested_spawns(call):
    """-> how many agent spawns a tool call requests (0 when a swarm action only inspects or stops)."""
    tool = str((call or {}).get("tool_name") or "").strip().lower()
    ti = (call or {}).get("tool_input") or {}
    if tool == "swarm":
        if str(ti.get("action") or "").strip().lower() != "add":
            return 0
        tasks = ti.get("tasks")
        if isinstance(tasks, list) and tasks:
            return len(tasks)
        try:
            return max(1, int(ti.get("n") or 1))
        except (TypeError, ValueError):
            return 1
    return 1


def antigravity_spawn_refusal(payload):
    """-> refusal text for an Antigravity PreToolUse payload when Session Mode forbids spawning, else None."""
    call = (payload or {}).get("toolCall") or {}
    name = str(call.get("name") or "").strip().lower()
    if name not in AGY_SPAWN_TOOLS:
        return None
    return spawn_refusal({"session_id": (payload or {}).get("conversationId") or "unknown",
                          "tool_name": name, "tool_input": call.get("args") or {}})



def inherit(src_record, sid):
    """A rotated or peer session starts under the same mode (section D of the findings): write the carried record."""
    code = (src_record or {}).get("mode")
    if code not in MODES:
        return None
    p = _path(sid)
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = dict(src_record, inherited=True)
    p.write_text(json.dumps(rec), encoding="utf-8")
    return rec


def spawn_refusal(call):
    """-> the refusal text for an Agent/Task spawn the session's mode does not allow, or None. Counts an allowed spawn.
    An Explore sub-agent must run on Haiku (F2.3): any other model is refused."""
    ti = call.get("tool_input") or {}
    kind = str(ti.get("subagent_type") or ti.get("TypeName") or "").strip().lower()
    model = str(ti.get("model") or ti.get("Model") or "").strip().lower()
    if kind == "explore" and "haiku" not in model:
        return ("EXPLORE ON HAIKU ONLY (rules/CORE.md SUB-AGENTS): an Explore sub-agent is a search, and searches run "
                "on the cheapest model. Pass model \"haiku\", or search with the harness: "
                "`pfind --content -- needle` (text) or `fieldkit size find --name '*.py' --paths .` (files).")
    if kind == "research" and model not in ("flash_lite", "flash"):
        return ("RESEARCH ON FLASH_LITE/FLASH ONLY (rules/CORE.md SUB-AGENTS): an Antigravity research sub-agent is a "
                "search and must run on `flash_lite` or `flash` (never `inherit` or `pro`). Pass Model `flash_lite` "
                "or `flash`, or search directly with `fieldkit size find`.")
    want = requested_spawns(call)
    if want <= 0:
        return None
    sid = session_id(call)
    rec = current(sid)
    cap = int(rec["cap"])
    economy = rec.get("speed") == "economy"
    tool = str(call.get("tool_name") or "").strip().lower()
    cheap = CHEAP_SEARCH.get(kind)
    from . import subslots
    live = tool in ("agent", "task") and subslots.known(call)
    if economy and cheap and cheap in model and live:
        why = subslots.admit(call, rec, _path(sid, ".running.json"))
        return why and (f"SESSION MODE {rec['mode']} (economy): {why}. Until then do the work yourself with "
                        "`python -m fieldkit size find`.")
    if economy and cheap and cheap in model and tool in ("agent", "task", "invoke_subagent"):
        used = spawned(sid, ".searches")
        if used < ECONOMY_SEARCHES:
            count_spawn(sid, suffix=".searches")
            return None
        return (f"SESSION MODE {rec['mode']} (economy): all {ECONOMY_SEARCHES} read/search sub-agents are used. "
                "Do the work yourself with `python -m fieldkit size find`.")
    already = spawned(sid)
    n = already + want - 1
    if n >= cap:
        who = (f'only read/search sub-agents (subagent_type "Explore", model "haiku", {ECONOMY_SEARCHES} per session)'
               if economy else f"at most {cap} in all")
        return (f"SESSION MODE {rec['mode']} ({rec['speed']}): {who}; {already} already spawned. Do the work yourself with "
                "the harness tools (pfind for text, `fieldkit size find` for files). Only the owner changes the mode: "
                "`python -m fieldkit route choose --session-mode 2|3|4a|4b|4c|5a|5b|5c` after they say so; never raise it "
                "yourself.")
    why = subslots.admit(call, rec, _path(sid, ".running.json")) if live else None
    if why:
        return f"SESSION MODE {rec['mode']} ({rec['speed']}): {why}."
    count_spawn(sid, want)
    return None
