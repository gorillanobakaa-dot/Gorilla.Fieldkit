"""P106 / I-98 screen guard: computer-use takes the owner's screen, so it is refused unless the owner-away flag is set.

The flag is state/coordination/OWNER_AWAY.json, written only by `python -m fieldkit.lifecycle.screenguard away WHY`
(the owner or Zero, when the owner has left the keyboard) and removed by `back`. Only mcp__computer-use__* calls are
judged: every other tool (Bash, Read, ...) passes untouched, so a headless job that never calls computer-use is never
blocked. An unreadable flag means "owner present": the screen stays the owner's (fail closed for this tool only)."""
import json
import sys
import time
from pathlib import Path

from ..core.settings import state_root

PREFIXES = ("mcp__computer-use__", "mcp__computer_use__")

def is_screen_tool(name):
    return str(name or "").lower().startswith(PREFIXES)

def flag_path():
    return Path(state_root()) / "state" / "coordination" / "OWNER_AWAY.json"

def away():
    """-> the flag's dict when the owner is away, else None. Unreadable or malformed = not away."""
    try:
        d = json.loads(flag_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("away") is True else None
    except (OSError, ValueError):
        return None

def refusal(call):
    """-> the refusal text for a computer-use call while the owner is at the keyboard, else None."""
    if not is_screen_tool(call.get("tool_name")) or away():
        return None
    return ("SCREEN GUARD: computer-use would take the screen while the owner may be working on it (2026-12-13, "
            "Wave 2.2 did). It passes only when the owner is away: `python -m fieldkit.lifecycle.screenguard away "
            "WHY` sets the flag (owner or Zero only), `back` clears it. Do the job without the screen, or ask Zero: "
            "fieldkit zero send.")

def set_away(why):
    p = flag_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"away": True, "why": why, "at": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")

def set_back():
    try:
        flag_path().unlink()
    except OSError:
        pass

def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] == ["away"] and len(a) > 1:
        set_away(" ".join(a[1:]))
    elif a[:1] == ["back"]:
        set_back()
    elif a[:1] in (["--help"], ["-h"], ["help"]):
        print("usage: screenguard away WHY | back | status")
        return 0
    elif a[:1] != ["status"]:
        print("usage: screenguard away WHY | back | status")
        return 2
    print("owner away" if away() else "owner present: computer-use refused")
    return 0

if __name__ == "__main__":
    sys.exit(main())
